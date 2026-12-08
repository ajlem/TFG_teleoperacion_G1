using UnityEngine;
using UnityEngine.UI;

/// <summary>
/// Poner este script a un GameObject de Toggle de la UI.
/// Activa/desactiva un GameObject objetivo cuando cambia el toggle.
/// </summary>
public class ToggleActivator : MonoBehaviour
{
    [Header("Target")]
    [Tooltip("El GameObject que se activará/desactivará.")]
    public GameObject targetObject;

    [Header("Optional")]
    [Tooltip("Si no se asigna, se usa el componente Toggle de este GameObject.")]
    public Toggle toggle;

    private void Start()
    {
        // Si no se asignó ningún Toggle, intentar obtenerlo de este GameObject
        if (toggle == null){
            toggle = GetComponent<Toggle>();
        }

        if (toggle != null)
        {
            // Establecer el estado inicial del objetivo para que coincida con el valor actual del toggle
            if (targetObject != null)
                targetObject.SetActive(toggle.isOn);

            // Agregar un listener persistente al evento de cambio de valor del toggle
            toggle.onValueChanged.AddListener(OnToggleChanged);
        }
        else {
            Debug.LogWarning("No se encontró ningún componente Toggle en este GameObject.", this);
        }
    }

    /// <summary>
    /// Se llama cada vez que cambia el valor del toggle.
    /// </summary>
    /// <param name="isOn">El nuevo estado del toggle</param>
    private void OnToggleChanged(bool isOn)
    {
        if (targetObject != null){
            targetObject.SetActive(isOn);
        }
    }
}