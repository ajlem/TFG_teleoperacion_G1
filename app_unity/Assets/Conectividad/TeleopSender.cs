using System.Collections.Generic;
using System.IO;
using System.Net.Sockets;
using UnityEngine;
using UnityEngine.XR;
using UnityEngine.XR.Hands;

public class TeleopSender : MonoBehaviour
{
    public enum Mode { Controller = 0, Hand = 1 }

    [Header("Network (predeterminados para el Inspector)")]
    public string serverIp = "192.168.1.50";
    public int serverPort = 9000;
    public float sendRateHz = 90f;

    [Header("Referencias")]
    public Transform headTransform;
    public Transform leftControllerTransform;
    public Transform rightControllerTransform;

    [Header("Detección de modo")]
    public bool autoDetectMode = true;
    public Mode manualMode = Mode.Controller;
    public GameObject leftHandGO;
    public GameObject rightHandGO;

    // -- PRUEBA --
    [SerializeField] private bool _debugConnected;
    public bool DebugConnected => _debugConnected;

    static readonly XRHandJointID[] WebXRJointOrder = {
        XRHandJointID.Wrist,
        XRHandJointID.ThumbMetacarpal, XRHandJointID.ThumbProximal, XRHandJointID.ThumbDistal, XRHandJointID.ThumbTip,
        XRHandJointID.IndexMetacarpal, XRHandJointID.IndexProximal, XRHandJointID.IndexIntermediate, XRHandJointID.IndexDistal, XRHandJointID.IndexTip,
        XRHandJointID.MiddleMetacarpal, XRHandJointID.MiddleProximal, XRHandJointID.MiddleIntermediate, XRHandJointID.MiddleDistal, XRHandJointID.MiddleTip,
        XRHandJointID.RingMetacarpal, XRHandJointID.RingProximal, XRHandJointID.RingIntermediate, XRHandJointID.RingDistal, XRHandJointID.RingTip,
        XRHandJointID.LittleMetacarpal, XRHandJointID.LittleProximal, XRHandJointID.LittleIntermediate, XRHandJointID.LittleDistal, XRHandJointID.LittleTip,
    };

    private UdpClient udp;
    private float sendInterval;
    private float timer;
    private InputDevice leftDev, rightDev;
    private XRHandSubsystem handSubsystem;
    private bool connected = false;

    void Start()
    {
        sendInterval = 1f / sendRateHz;
        if (headTransform == null) headTransform = Camera.main.transform;

        var subs = new List<XRHandSubsystem>();
        SubsystemManager.GetSubsystems(subs);
        if (subs.Count > 0) handSubsystem = subs[0];

        // NO conectar automáticamente. Dejar desconectado.
    }

    [ContextMenu("Toggle Connection")]
    private void ToggleConnection()
    {
        if (connected) Disconnect();
        else Connect(serverIp, serverPort);
    }

    /// <summary>
    /// Conectar a la IP y puerto UDP indicados.
    /// </summary>
    public void Connect(string ip, int port, float sendRateHz = 90f)
    {
        if (connected) return;

        serverIp = ip;
        serverPort = port;
        this.sendRateHz = sendRateHz;          // actualizar el campo
        sendInterval = 1f / sendRateHz;        // recalcular el intervalo
        udp = new UdpClient();
        udp.Connect(serverIp, serverPort);
        connected = true;
        _debugConnected = true;      // sincronizar el inspector
    }

    /// <summary>
    /// Desconectar y detener el envío.
    /// </summary>
    public void Disconnect()
    {
        if (!connected) return;

        connected = false;
        udp?.Close();
        udp = null;
        _debugConnected = false;
    }

    void Update()
    {
        if (!connected) return;   // no hacer nada si no está conectado

        timer += Time.deltaTime;
        if (timer < sendInterval) return;
        timer = 0f;

        if (!leftDev.isValid)  leftDev  = InputDevices.GetDeviceAtXRNode(XRNode.LeftHand);
        if (!rightDev.isValid) rightDev = InputDevices.GetDeviceAtXRNode(XRNode.RightHand);

        Mode mode = autoDetectMode ? DetectMode() : manualMode;
        byte[] packet = mode == Mode.Hand ? BuildHandPacket() : BuildControllerPacket();
        if (packet != null) udp.Send(packet, packet.Length);
    }

    // ---------------------------------------------------------------------
    // A partir de aquí se hace la "magia" de construir los paquetes de datos para enviar al robot, ya sea en modo controlador o modo mano.
    // Son funciones "helper" o utilitarias necesarias y relevantes para construir los paquetes de datos.
    // ---------------------------------------------------------------------
    Mode DetectMode()
    {
        bool handActive = (leftHandGO != null && leftHandGO.activeInHierarchy) ||
                           (rightHandGO != null && rightHandGO.activeInHierarchy);
        return handActive ? Mode.Hand : Mode.Controller;
    }

    byte[] BuildControllerPacket()
    {
        using var ms = new MemoryStream();
        using var w = new BinaryWriter(ms);
        w.Write((byte)Mode.Controller);
        WriteMat4(w, headTransform.position, headTransform.rotation);
        WriteMat4(w, leftControllerTransform.position, leftControllerTransform.rotation);
        WriteMat4(w, rightControllerTransform.position, rightControllerTransform.rotation);
        WriteCtrl(w, leftDev);
        WriteCtrl(w, rightDev);
        return ms.ToArray();
    }

    byte[] BuildHandPacket()
    {
        if (handSubsystem == null) return null;
        var left = handSubsystem.leftHand;
        var right = handSubsystem.rightHand;
        if (!left.isTracked && !right.isTracked) return null;

        using var ms = new MemoryStream();
        using var w = new BinaryWriter(ms);
        w.Write((byte)Mode.Hand);
        WriteMat4(w, headTransform.position, headTransform.rotation);
        WriteHandJoint(w, left, XRHandJointID.Wrist);
        WriteHandJoint(w, right, XRHandJointID.Wrist);
        foreach (var j in WebXRJointOrder) WriteHandJoint(w, left, j);
        foreach (var j in WebXRJointOrder) WriteHandJoint(w, right, j);
        WriteHandState(w, left);
        WriteHandState(w, right);
        return ms.ToArray();
    }

    void WriteHandJoint(BinaryWriter w, XRHand hand, XRHandJointID id)
    {
        var joint = hand.GetJoint(id);
        if (joint.TryGetPose(out Pose p)) WriteMat4(w, p.position, p.rotation);
        else WriteMat4(w, Vector3.zero, Quaternion.identity);
    }

    void WriteHandState(BinaryWriter w, XRHand hand)
    {
        float pinchCm = 15f;
        bool pinch = false;
        if (hand.GetJoint(XRHandJointID.ThumbTip).TryGetPose(out Pose t) &&
            hand.GetJoint(XRHandJointID.IndexTip).TryGetPose(out Pose i))
        {
            pinchCm = Vector3.Distance(t.position, i.position) * 100f;
            pinch = pinchCm < 2.0f;
        }
        w.Write(pinch); w.Write(pinchCm);
        w.Write(false); w.Write(0f);
    }

    static void WriteMat4(BinaryWriter w, Vector3 pos, Quaternion rot)
    {
        Vector3 p = new Vector3(pos.x, pos.y, -pos.z);
        Quaternion q = new Quaternion(-rot.x, -rot.y, rot.z, rot.w);
        Matrix4x4 m = Matrix4x4.TRS(p, q, Vector3.one);
        for (int c = 0; c < 4; c++)
        {
            Vector4 col = m.GetColumn(c);
            w.Write(col.x); w.Write(col.y); w.Write(col.z); w.Write(col.w);
        }
    }

    static void WriteCtrl(BinaryWriter w, InputDevice d)
    {
        d.TryGetFeatureValue(CommonUsages.triggerButton, out bool trig);
        d.TryGetFeatureValue(CommonUsages.trigger, out float trigVal);
        d.TryGetFeatureValue(CommonUsages.gripButton, out bool sq);
        d.TryGetFeatureValue(CommonUsages.grip, out float sqVal);
        d.TryGetFeatureValue(CommonUsages.primary2DAxisClick, out bool thumb);
        d.TryGetFeatureValue(CommonUsages.primary2DAxis, out Vector2 thumbVal);
        d.TryGetFeatureValue(CommonUsages.primaryButton, out bool aBtn);
        d.TryGetFeatureValue(CommonUsages.secondaryButton, out bool bBtn);
        w.Write(trig); w.Write(trigVal); w.Write(sq); w.Write(sqVal);
        w.Write(thumb); w.Write(thumbVal.x); w.Write(thumbVal.y); w.Write(aBtn); w.Write(bBtn);
    }

    void OnDestroy()
    {
        Disconnect();
    }
}