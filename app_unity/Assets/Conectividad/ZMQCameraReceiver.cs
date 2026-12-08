using UnityEngine;
using UnityEngine.UI;
using NetMQ;
using NetMQ.Sockets;
using System.Threading;
using System.Collections.Concurrent;

public class ZMQCameraReceiver : MonoBehaviour
{
    public string zmqAddress = "tcp://192.168.1.99:55555";
    public RawImage displayImage;

    // ---- TEST ----
    [SerializeField] private bool _debugConnected;   // indicador de solo lectura (por convención, _ para campos privados)
    public bool DebugConnected => _debugConnected;   // getter de la propiedad

    private SubscriberSocket subscriber;
    private Thread receiveThread;
    private volatile bool running = false;
    private ConcurrentQueue<byte[]> frameQueue = new ConcurrentQueue<byte[]>();
    private Texture2D texture;
    private readonly object stateLock = new object();

    [ContextMenu("Toggle Connection")]
    private void ToggleConnection()
    {
        if (running) Disconnect();
        else Connect(zmqAddress);
    }

    void Start()
    {
        // Solo crear la textura; no conectar automáticamente
        texture = new Texture2D(2, 2);
        displayImage.texture = texture;
    }

    /// <summary>
    /// Conectar a la dirección ZMQ indicada. No hace nada si ya está conectado.
    /// </summary>
    public void Connect(string address)
    {
        lock (stateLock)
        {
            if (running) return;   // ya conectado

            zmqAddress = address;
            subscriber = new SubscriberSocket();
            subscriber.Connect(zmqAddress);
            subscriber.Subscribe("");

            running = true;
            _debugConnected = true;   // sincronizar el toggle del inspector
            receiveThread = new Thread(ReceiveLoop);
            receiveThread.IsBackground = true;
            receiveThread.Start();       
        }
    }

    /// <summary>
    /// Desconectar y detener el hilo receptor.
    /// </summary>
    public void Disconnect()
    {
        lock (stateLock)
        {
            if (!running) return;

            running = false;
            if (receiveThread != null && receiveThread.IsAlive){
                receiveThread.Join(500);
            }

            subscriber?.Dispose();
            subscriber = null;
            _debugConnected = false;
        }
    }

    void ReceiveLoop()
    {
        while (running)
        {
            try
            {
                if (subscriber.TryReceiveFrameBytes(System.TimeSpan.FromMilliseconds(5), out byte[] frameData))
                {
                    if (frameData != null && frameData.Length > 0)
                    {
                        // Mantener solo el último frame
                        while (frameQueue.Count > 0){
                            frameQueue.TryDequeue(out _);
                        }
                        frameQueue.Enqueue(frameData);
                    }
                }
            }
            catch (System.Exception ex)
            {
                Debug.LogError($"Error de recepción: {ex.Message}");
                Thread.Sleep(5);
            }
        }
    }

    void Update()
    {
        if (frameQueue.TryDequeue(out byte[] latestFrame))
        {
            if (texture.LoadImage(latestFrame))
            {
                displayImage.texture = texture;
            }
        }
    }

    void OnDestroy()
    {
        Disconnect();
    }
}