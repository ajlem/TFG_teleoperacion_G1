using UnityEngine;
using UnityEngine.UI;
using TMPro;

public class ManualConnectionPanel : MonoBehaviour
{
    [Header("Objetivos de conexión")]
    [SerializeField] private ZMQCameraReceiver cameraReceiver;
    [SerializeField] private TeleopSender teleopSender;

    [Header("Campos de entrada de UI")]
    [SerializeField] private TMP_InputField ipInput;
    [SerializeField] private TMP_InputField teleopPortInput;
    [SerializeField] private TMP_InputField zmqCamPortInput;
    [SerializeField] private TMP_InputField sendRateHzInput;

    [Header("Botón de conexión")]
    [SerializeField] private Button connectButton;
    [SerializeField] private TMP_Text connectButtonText;

    [Header("Colores")]
    [SerializeField] private Color connectColor = new Color(0.2f, 0.8f, 0.2f);
    [SerializeField] private Color disconnectColor = Color.red;

    // Propiedad pública para exponer el estado de conexión
    public bool IsConnected { get; private set; }

    void Start()
    {
        if (connectButton != null)
            connectButton.onClick.AddListener(OnConnectButtonPressed);

        UpdateUI();
    }

    // Métodos públicos para control externo
    public void SetIP(string ip) { ipInput.text = ip; }
    public void SetTeleopPort(int port) { teleopPortInput.text = port.ToString(); }
    public void SetCamPort(int port) { zmqCamPortInput.text = port.ToString(); }

    public void Connect()
    {
        if (!IsConnected)
            OnConnectButtonPressed(); // realizará la conexión
    }

    public void Disconnect()
    {
        if (IsConnected)
            OnConnectButtonPressed(); // realizará la desconexión
    }

    private void OnConnectButtonPressed()
    {
        if (IsConnected)
            DisconnectInternal();
        else
            ConnectInternal();
    }

    private void ConnectInternal()
    {
        string ip = ipInput.text.Trim();
        if (string.IsNullOrEmpty(ip))
        {
            Debug.LogWarning("[Manual] La dirección IP está vacía.");
            return;
        }

        if (!int.TryParse(teleopPortInput.text, out int teleopPort))
        {
            Debug.LogWarning("[Manual] Puerto de teleoperación inválido.");
            return;
        }

        if (!int.TryParse(zmqCamPortInput.text, out int camPort))
        {
            Debug.LogWarning("[Manual] Puerto de cámara ZMQ inválido.");
            return;
        }

        float sendHz = 90f;
        if (sendRateHzInput != null && !string.IsNullOrEmpty(sendRateHzInput.text))
        {
            if (!float.TryParse(sendRateHzInput.text.Trim(), out sendHz) || sendHz <= 0f)
            {
                Debug.LogWarning("[Manual] Frecuencia de envío inválida, usando 90 por defecto.");
                sendHz = 90f;
            }
        }

        cameraReceiver.Connect($"tcp://{ip}:{camPort}");
        teleopSender.Connect(ip, teleopPort, sendHz);

        IsConnected = true;
        UpdateUI();
    }

    private void DisconnectInternal()
    {
        cameraReceiver.Disconnect();
        teleopSender.Disconnect();

        IsConnected = false;
        UpdateUI();
    }

    private void UpdateUI()
    {
        if (ipInput != null) ipInput.interactable = !IsConnected;
        if (teleopPortInput != null) teleopPortInput.interactable = !IsConnected;
        if (zmqCamPortInput != null) zmqCamPortInput.interactable = !IsConnected;
        if (sendRateHzInput != null) sendRateHzInput.interactable = !IsConnected;

        if (connectButtonText != null)
            connectButtonText.text = IsConnected ? "DISCONNECT" : "CONNECT";

        if (connectButton != null)
        {
            var image = connectButton.targetGraphic as Image;
            if (image != null)
                image.color = IsConnected ? disconnectColor : connectColor;
        }
    }


    public string GetCurrentIP()
    {
        return ipInput != null ? ipInput.text.Trim() : "";
    }

    public int GetCurrentTeleopPort()
    {
        if (teleopPortInput != null && int.TryParse(teleopPortInput.text.Trim(), out int port))
            return port;
        return 0;
    }
}