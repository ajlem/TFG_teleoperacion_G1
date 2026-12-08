using UnityEngine;
using TMPro;
using System.Net;
using System.Net.Sockets;
using System.Threading;
using System.Text;

public class BatteryReceiver : MonoBehaviour
{
    [Header("UDP Settings")]
    public int listenPort = 5577;
    public float timeoutSeconds = 15f;    // ocultar la interfaz después de este tiempo sin mensaje

    [Header("UI")]
    public GameObject batteryUIParent;    // contenedor con RawImage y Text
    public TextMeshProUGUI batteryText;   // muestra el porcentaje

    [Header("Debug")]
    public bool enableBattery = true;     // activar/desactivar la función (se puede desde el Inspector o desde otro script)

    private UdpClient udpClient;
    private Thread listenerThread;
    private volatile bool isRunning = true;
    private volatile int lastBatteryValue = -1;
    private long lastReceivedTicks = 0;   // timestamp para subprocesos

    void Start()
    {
        if (!enableBattery)
        {
            HideBatteryUI();
            return;
        }

        StartListening();
    }

    void StartListening()
    {
        try
        {
            udpClient = new UdpClient(listenPort);
            udpClient.EnableBroadcast = true;
            listenerThread = new Thread(ListenLoop) { IsBackground = true };
            listenerThread.Start();
            Debug.Log($"[BatteryReceiver] Escuchando en el puerto {listenPort}");
        }
        catch (System.Exception e)
        {
            Debug.LogError($"[BatteryReceiver] Error al iniciar el listener UDP: {e.Message}");
        }
    }

    void ListenLoop()
    {
        IPEndPoint remoteEP = new IPEndPoint(IPAddress.Any, listenPort);
        while (isRunning)
        {
            try
            {
                byte[] data = udpClient.Receive(ref remoteEP);
                string msg = Encoding.UTF8.GetString(data).Trim();
                if (int.TryParse(msg, out int battery))
                {
                    battery = Mathf.Clamp(battery, 0, 100);
                    lastBatteryValue = battery;
                    // Timestamp para subprocesos usando DateTime.UtcNow.Ticks
                    lastReceivedTicks = System.DateTime.UtcNow.Ticks;
                }
            }
            catch (SocketException)
            {
                // Socket cerrado: salir del bucle
                break;
            }
            catch (System.Exception e)
            {
                if (isRunning)  // evitar registrar si estamos cerrando
                    Debug.LogWarning($"[BatteryReceiver] Excepción en el hilo de escucha: {e.Message}");
            }
        }
    }

    void Update()
    {
        // Si la función de batería está desactivada, asegurarse de que la interfaz esté oculta
        if (!enableBattery)
        {
            if (batteryUIParent != null && batteryUIParent.activeSelf)
                HideBatteryUI();
            return;
        }

        // Verificar tiempo de espera usando ticks
        if (lastBatteryValue >= 0)
        {
            long nowTicks = System.DateTime.UtcNow.Ticks;
            float elapsed = (nowTicks - lastReceivedTicks) / (float)System.TimeSpan.TicksPerSecond;
            if (elapsed > timeoutSeconds)
            {
                // Tiempo de espera agotado: ocultar la interfaz y reiniciar
                lastBatteryValue = -1;
                HideBatteryUI();
            }
            else
            {
                // Aún válido : mostrar/actualizar la interfaz
                ShowBatteryUI(lastBatteryValue);
            }
        }
    }

    void ShowBatteryUI(int percentage)
    {
        if (batteryUIParent != null && !batteryUIParent.activeSelf)
            batteryUIParent.SetActive(true);

        if (batteryText != null)
            batteryText.text = $"{percentage}%";
    }

    void HideBatteryUI()
    {
        if (batteryUIParent != null && batteryUIParent.activeSelf)
            batteryUIParent.SetActive(false);
    }

    // Método público para activar/desactivar la función desde otros scripts
    public void SetBatteryEnabled(bool enabled)
    {
        if (enableBattery == enabled) return;

        enableBattery = enabled;
        if (enabled)
        {
            // Reiniciar la escucha si se detuvo
            if (udpClient == null || listenerThread == null || !listenerThread.IsAlive)
            {
                isRunning = true;
                StartListening();
            }
            // Reiniciar la marca de tiempo para evitar ocultar inmediatamente
            lastReceivedTicks = System.DateTime.UtcNow.Ticks;
        }
        else
        {
            // Detener la escucha y ocultar la interfaz
            isRunning = false;
            udpClient?.Close();
            listenerThread?.Join(300);
            udpClient = null;
            listenerThread = null;
            HideBatteryUI();
            lastBatteryValue = -1;
        }
    }

    void OnDestroy()
    {
        isRunning = false;
        udpClient?.Close();
        listenerThread?.Join(300);
    }
}