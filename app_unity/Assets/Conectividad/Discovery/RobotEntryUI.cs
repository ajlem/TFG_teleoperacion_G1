using UnityEngine;
using TMPro;
using System;
using UnityEngine.UI;

public class RobotEntryUI : MonoBehaviour
{
    [SerializeField] private TMP_Text nameText;
    [SerializeField] private TMP_Text detailsText;
    [SerializeField] private Button connectButton;

    private Action<RobotDiscoveryListener.RobotInfo> onConnectCallback;
    private RobotDiscoveryListener.RobotInfo currentInfo;

    private void Awake()
    {
        connectButton.onClick.AddListener(OnConnectClicked);
    }

    public void Setup(RobotDiscoveryListener.RobotInfo info, Action<RobotDiscoveryListener.RobotInfo> onConnect)
    {
        currentInfo = info;
        onConnectCallback = onConnect;

        nameText.text = $"<b>{info.robot_name}</b>";
        detailsText.text = $"IP: {info.ip}\nZMQ: {info.teleop_cmd_port} / TELEOP: {info.video_port}";
    }

    private void OnConnectClicked()
    {
        onConnectCallback?.Invoke(currentInfo);
    }
}