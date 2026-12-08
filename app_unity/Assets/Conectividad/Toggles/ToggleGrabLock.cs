using UnityEngine;
using UnityEngine.UI;
using UnityEngine.XR.Interaction.Toolkit;
using UnityEngine.XR.Interaction.Toolkit.Interactables;

public class ToggleGrabLock : MonoBehaviour
{
    [Header("Toggle")]
    [Tooltip("El Toggle de la UI que controla la capacidad de agarrar")]
    public Toggle toggle;

    [Header("Targets")]
    [Tooltip("Todos los XR Grab Interactables que se bloquearán/desbloquearán")]
    public XRGrabInteractable[] grabInteractables;

    [Header("Options")]
    [Tooltip("Estado inicial del toggle y la capacidad de agarre")]
    public bool startGrabbable = true;

    private void Start()
    {
        // Si no se asignó ningún toggle, obtener uno de este GameObject
        if (toggle == null){
            toggle = GetComponent<Toggle>();
        }

        if (toggle == null)
        {
            Debug.LogError("ToggleGrabLock: No se encontró ningún componente Toggle! ASIGNA ALGO.", this);
            return;
        }

        // Establecer el estado inicial
        SetGrabbable(startGrabbable);
        toggle.isOn = startGrabbable;

        // Listener de cambios
        toggle.onValueChanged.AddListener(OnToggleChanged);
    }

    private void OnToggleChanged(bool isOn)
    {
        SetGrabbable(isOn);
    }

    private void SetGrabbable(bool isOn)
    {
        foreach (XRGrabInteractable interactable in grabInteractables)
        {
            if (interactable != null){
                interactable.enabled = isOn;
            }
        }
    }

    // Método público para cambiar el estado desde otros scripts
    public void SetGrabState(bool isOn)
    {
        if (toggle != null){
            toggle.isOn = isOn;
        }
        else {
            SetGrabbable(isOn);
        }
    }
}