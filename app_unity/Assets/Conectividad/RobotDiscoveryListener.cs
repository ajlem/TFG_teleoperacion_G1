using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Sockets;
using System.Threading;
using UnityEngine;
using TMPro;

public class RobotDiscoveryListener : MonoBehaviour
{
    public int listenPort = 9999;
    public float debugPrintIntervalS = 2.5f;
    public TextMeshProUGUI robotsListText;
    public RobotEntryUI entryPrefab;
    public Transform entriesParent;
    public float robotTimeout = 5f;

    [Header("Depuración")]
    public bool sendDebugRobot = true;   // Activar/desactivar robot de autoprueba 127.0.0.1

    [Header("Integración")]
    public ManualConnectionPanel manualConnectionPanel; // referencia al panel manual

    [Header("Objetivos de conexión (fallback)")]
    [SerializeField] private ZMQCameraReceiver cameraReceiver;
    [SerializeField] private TeleopSender teleopSender;

    [Serializable] public class RobotInfo
    {
        public string robot_name;
        public string ip;
        public int teleop_cmd_port;
        public int video_port;
    }

    class Entry
    {
        public RobotInfo info;
        public long lastSeenTicks;      // usando ticks para tiempo seguro entre subprocesos
        public RobotEntryUI uiEntry;
    }

    UdpClient udp;
    Thread listenThread;
    volatile bool running = true;
    volatile bool discoveryActive = true;
    readonly Dictionary<string, Entry> robots = new Dictionary<string, Entry>();
    readonly object robotsLock = new object();
    float timer;
    bool wasConnected = false;          // rastrear el estado de conexión del panel manual

    void Start()
    {
        Debug.Log("[Discovery] Start() llamado.");
        StartDiscovery();

        // Paquete de autoprueba (solo si está habilitado)
        if (sendDebugRobot)
        {
            string testJson = "{\"robot_name\":\"test\",\"ip\":\"127.0.0.1\",\"teleop_cmd_port\":0,\"video_port\":0}";
            byte[] testData = System.Text.Encoding.UTF8.GetBytes(testJson);
            udp.Send(testData, testData.Length, "127.0.0.1", listenPort);
            Debug.Log("[Discovery] Paquete de autoprueba enviado.");
        }
    }

    void StartDiscovery()
    {
        discoveryActive = true;
        running = true;
        udp = new UdpClient(listenPort) { EnableBroadcast = true };
        listenThread = new Thread(Listen) { IsBackground = true };
        listenThread.Start();
        wasConnected = false; // reiniciar estado
        UpdateRobotsListText(""); // limpiar mensaje
    }

    void StopDiscovery()
    {
        discoveryActive = false;
        running = false;
        udp?.Close();
        listenThread?.Join(300);
    }

    void Listen()
    {
        var ep = new IPEndPoint(IPAddress.Any, listenPort);
        Debug.Log("[Discovery] Hilo de escucha iniciado. Enlazado al puerto " + listenPort);
        while (running)
        {
            try
            {
                if (udp.Available > 0)
                {
                    byte[] data = udp.Receive(ref ep);
                    string raw = System.Text.Encoding.UTF8.GetString(data);
                    var info = JsonUtility.FromJson<RobotInfo>(raw);
                    if (info == null || string.IsNullOrEmpty(info.ip))
                        continue;

                    lock (robotsLock)
                    {
                        if (!robots.TryGetValue(info.ip, out Entry entry))
                        {
                            entry = new Entry { info = info };
                            robots[info.ip] = entry;
                        }
                        entry.info = info;
                        // Almacenar ticks en lugar de Time.time (seguro para subprocesos)
                        entry.lastSeenTicks = DateTime.UtcNow.Ticks;
                    }
                }
                else
                {
                    Thread.Sleep(20);
                }
            }
            catch (SocketException) { }
            catch (Exception e) { Debug.LogWarning("[Discovery] Excepción: " + e.Message); }
        }
        Debug.Log("[Discovery] Hilo de escucha finalizado.");
    }

    void Update()
    {
        // --- Manejar el estado de conexión desde el panel manual ---
        if (manualConnectionPanel != null)
        {
            bool currentConnected = manualConnectionPanel.IsConnected;
            if (currentConnected && !wasConnected)
            {
                // Recién conectado - detener descubrimiento y mostrar mensaje
                StopDiscovery();
                ClearRobotUI();
                if (robotsListText != null)
                    robotsListText.text = "[CONEXIÓN ACTIVA - DESCONECTAR PARA INICIAR BÚSQUEDA]";
            }
            else if (!currentConnected && wasConnected)
            {
                // Recién desconectado - reiniciar descubrimiento
                StartDiscovery();
                // Limpiar el mensaje (será reemplazado por la lista de robots o "sin robots")
                if (robotsListText != null)
                    robotsListText.text = "";
            }
            wasConnected = currentConnected;

            // Si está conectado, omitir la actualización normal de descubrimiento
            if (currentConnected)
            {
                timer = 0f; // reiniciar temporizador para no interferir
                return;
            }
        }

        // --- Actualización normal de descubrimiento (solo cuando no está conectado) ---
        if (discoveryActive)
        {
            lock (robotsLock)
            {
                // Instanciar entradas de UI para nuevos robots
                foreach (var entry in robots.Values)
                {
                    if (entry.uiEntry == null)
                    {
                        var go = Instantiate(entryPrefab, entriesParent);
                        entry.uiEntry = go.GetComponent<RobotEntryUI>();
                    }
                    entry.uiEntry.Setup(entry.info, ConnectToRobot);
                }

                // Eliminar robots que han agotado el tiempo usando ticks
                long nowTicks = DateTime.UtcNow.Ticks;
                var toRemove = new List<string>();
                foreach (var kv in robots)
                {
                    float elapsed = (nowTicks - kv.Value.lastSeenTicks) / (float)TimeSpan.TicksPerSecond;
                    if (elapsed > robotTimeout)
                        toRemove.Add(kv.Key);
                }
                foreach (var key in toRemove)
                {
                    if (robots[key].uiEntry != null)
                        Destroy(robots[key].uiEntry.gameObject);
                    robots.Remove(key);
                }
            }
        }

        // Impresión de depuración
        timer += Time.deltaTime;
        if (timer >= debugPrintIntervalS)
        {
            timer = 0f;
            string summary;
            lock (robotsLock)
            {
                var lines = new List<string>();
                foreach (var kv in robots)
                    lines.Add($"{{robot_name: {kv.Value.info.robot_name}, ip: {kv.Value.info.ip}, teleop_cmd_port: {kv.Value.info.teleop_cmd_port}, video_port: {kv.Value.info.video_port}}}");
                summary = lines.Count > 0 ? string.Join("\n", lines) : "(aún no se encontraron robots)";
            }
            Debug.Log("[Discovery] Robots encontrados:\n" + summary);
            if (robotsListText != null && !wasConnected) // no sobrescribir el mensaje de conexión
                robotsListText.text = summary;
        }
    }

    void ConnectToRobot(RobotInfo info)
    {
        // Usar el panel manual si está disponible
        if (manualConnectionPanel != null)
        {
            // Rellenar los campos del panel manual
            manualConnectionPanel.SetIP(info.ip);
            manualConnectionPanel.SetTeleopPort(info.teleop_cmd_port);
            manualConnectionPanel.SetCamPort(info.video_port);
            // Opcionalmente configurar la frecuencia de envío? Mantener el valor existente.

            // Activar la conexión
            manualConnectionPanel.Connect();
        }
        else
        {
            // Fallback: conexión directa (comportamiento original)
            if (cameraReceiver == null || teleopSender == null)
            {
                Debug.LogError("[Discovery] ¡No se asignaron el receptor de cámara o el emisor de teleoperación!");
                return;
            }

            string videoAddr = $"tcp://{info.ip}:{info.video_port}";
            cameraReceiver.Connect(videoAddr);
            teleopSender.Connect(info.ip, info.teleop_cmd_port);

            // No podemos rastrear el estado de conexión sin panel manual, pero podemos detener el descubrimiento manualmente
            StopDiscovery();
            ClearRobotUI();
            if (robotsListText != null)
                robotsListText.text = "[CONEXIÓN ACTIVA - DESCONECTAR PARA INICIAR BÚSQUEDA]";
        }
    }

    void ClearRobotUI()
    {
        lock (robotsLock)
        {
            foreach (var entry in robots.Values)
            {
                if (entry.uiEntry != null)
                    Destroy(entry.uiEntry.gameObject);
            }
            robots.Clear();
        }
    }

    void UpdateRobotsListText(string msg)
    {
        if (robotsListText != null)
            robotsListText.text = msg;
    }

    void OnDestroy()
    {
        running = false;
        udp?.Close();
        listenThread?.Join(300);
    }
}