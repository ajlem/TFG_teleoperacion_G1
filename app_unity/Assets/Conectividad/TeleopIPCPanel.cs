using System;
using System.Collections.Generic;
using System.Threading;
using NetMQ;
using NetMQ.Sockets;
using UnityEngine;
using UnityEngine.UI;
using TMPro;

public class TeleopIPCPanel : MonoBehaviour
{
    [Header("Endpoint IPC (ZMQ)")]
    public string serverIp = "192.168.1.99";   // IP de respaldo
    public int cmdPort = 5560;                 // Puerto de comandos ZMQ
    public int hbPort = 5561;                 // Puerto de 'heartbeat' (latidos en español) ZMQ

    [Header("Integración")]
    public ManualConnectionPanel manualPanel;  
    public bool useManualPanelIp = true;       // si es true, usa la IP del panel manual cuando está conectado

    [Header("UI")]
    public Button startStopButton;
    public TextMeshProUGUI startStopLabel;
    public Button recordButton;
    public TextMeshProUGUI recordLabel;
    public Button quitButton;

    [Serializable]
    private class Heartbeat { public bool START, STOP, RECORD_RUNNING, RECORD_READY; }

    private RequestSocket reqSocket;
    private SubscriberSocket subSocket;
    private Thread hbThread, cmdThread;
    private volatile bool running = true;
    private volatile bool started, recordRunning, recordReady;
    private readonly Queue<string> pending = new Queue<string>();
    private readonly object cmdLock = new object();
    private int reqId = 0;

    private string currentIp = "";
    private int currentCmdPort = 0;
    private int currentHbPort = 0;
    private bool wasConnected = false;

    void Start()
    {
        AsyncIO.ForceDotNet.Force();

        startStopButton.onClick.AddListener(() => SendCommand(started ? "CMD_STOP" : "CMD_START"));
        recordButton.onClick.AddListener(() => SendCommand("CMD_RECORD_TOGGLE"));
        quitButton.onClick.AddListener(() => SendCommand("CMD_STOP"));

        // Conexión inicial (respaldo)
        Debug.Log($"[IPC] Inicio: conectando a {serverIp}:{cmdPort} (hb:{hbPort})");
        ConnectTo(serverIp, cmdPort, hbPort);
    }

    void Update()
    {
        // Determinar IP objetivo
        string targetIp = serverIp;
        bool manualConnected = (manualPanel != null && manualPanel.IsConnected);

        if (useManualPanelIp && manualConnected)
        {
            string ip = manualPanel.GetCurrentIP();
            if (!string.IsNullOrEmpty(ip))
            {
                targetIp = ip;
                //Debug.Log($"[IPC] Usando IP del panel manual: {targetIp}");
            }
            else
            {
                //Debug.LogWarning("[IPC] El panel manual está conectado pero la IP está vacía, usando respaldo.");
            }
        }

        // Los puertos siempre son fijos
        int targetCmd = cmdPort;
        int targetHb = hbPort;

        // -- Manejar conexión/desconexión --
        bool targetConnected = (manualConnected && useManualPanelIp && !string.IsNullOrEmpty(targetIp));

        if (targetConnected)
        {
            // Verificar si necesitamos reconectar (IP cambió)
            if (targetIp != currentIp || targetCmd != currentCmdPort || targetHb != currentHbPort)
            {
                Debug.Log($"[IPC] Reconectando a {targetIp}:{targetCmd} (hb:{targetHb})");
                ConnectTo(targetIp, targetCmd, targetHb);
            }
            wasConnected = true;
        }
        else
        {
            if (wasConnected)
            {
                Debug.Log("[IPC] El panel manual se desconectó, cerrando IPC.");
                DisconnectSockets();
                wasConnected = false;
            }


            if (!targetConnected && !running && !string.IsNullOrEmpty(serverIp))
            {
                // Reconectar al respaldo si tenemos una IP de respaldo
                Debug.Log($"[IPC] Sin conexión manual: reconectando al respaldo {serverIp}:{cmdPort}");
                ConnectTo(serverIp, cmdPort, hbPort);
                wasConnected = false;
            }
        }

        // --- Actualizar UI ---
        startStopLabel.text = started ? "STOP" : "START";
        startStopButton.image.color = started ? Color.red : Color.green;
        recordButton.interactable = recordReady || recordRunning;
        recordLabel.text = recordRunning ? "STOP REC" : "REC";
    }

    private void ConnectTo(string ip, int cmdPort, int hbPort)
    {
        if (ip == currentIp && cmdPort == currentCmdPort && hbPort == currentHbPort && running)
        {
            Debug.Log("[IPC] Ya conectado a este endpoint: omitiendo.");
            return;
        }

        // Desconectar antiguo
        DisconnectSockets();

        currentIp = ip;
        currentCmdPort = cmdPort;
        currentHbPort = hbPort;

        try
        {
            subSocket = new SubscriberSocket();
            subSocket.Connect($"tcp://{ip}:{hbPort}");
            subSocket.Subscribe("");
            Debug.Log($"[IPC] Suscriptor conectado a tcp://{ip}:{hbPort}");

            reqSocket = new RequestSocket();
            reqSocket.Connect($"tcp://{ip}:{cmdPort}");
            Debug.Log($"[IPC] Socket de solicitud conectado a tcp://{ip}:{cmdPort}");

            running = true;
            hbThread = new Thread(HeartbeatLoop) { IsBackground = true };
            hbThread.Start();
            cmdThread = new Thread(CommandLoop) { IsBackground = true };
            cmdThread.Start();

            Debug.Log($"[IPC] Totalmente conectado a {ip}:{cmdPort} (hb:{hbPort})");
        }
        catch (Exception e)
        {
            Debug.LogError($"[IPC] Error de conexión: {e.Message}");
            DisconnectSockets();
        }
    }

    private void DisconnectSockets()
    {
        running = false;
        hbThread?.Join(300);
        cmdThread?.Join(300);
        hbThread = null;
        cmdThread = null;

        reqSocket?.Dispose();
        subSocket?.Dispose();
        reqSocket = null;
        subSocket = null;

        currentIp = "";
        currentCmdPort = 0;
        currentHbPort = 0;
        Debug.Log("[IPC] Desconectado.");
    }

    private void HeartbeatLoop()
    {
        while (running)
        {
            try
            {
                if (subSocket != null && subSocket.TryReceiveFrameString(TimeSpan.FromMilliseconds(200), out string msg))
                {
                    Debug.Log($"[HB] {msg}");
                    var hb = JsonUtility.FromJson<Heartbeat>(msg);
                    started = hb.START;
                    recordRunning = hb.RECORD_RUNNING;
                    recordReady = hb.RECORD_READY;
                }
            }
            catch (Exception e)
            {
                if (running) Debug.LogWarning($"[IPC] Error en latido: {e.Message}");
            }
        }
    }

    private void CommandLoop()
    {
        while (running)
        {
            string cmd = null;
            lock (cmdLock) { if (pending.Count > 0) cmd = pending.Dequeue(); }
            if (cmd != null && reqSocket != null)
            {
                try
                {
                    reqSocket.SendFrame("{\"reqid\":" + (++reqId) + ",\"cmd\":\"" + cmd + "\"}");
                    reqSocket.TryReceiveFrameString(TimeSpan.FromSeconds(1), out _);
                }
                catch (Exception e)
                {
                    if (running) Debug.LogWarning($"[IPC] Error en el comando: {e.Message}");
                }
            }
            else
            {
                Thread.Sleep(20);
            }
        }
    }

    public void SendCommand(string cmd)
    {
        lock (cmdLock) pending.Enqueue(cmd);
    }

    void OnDestroy()
    {
        DisconnectSockets();
        NetMQConfig.Cleanup();
    }
}