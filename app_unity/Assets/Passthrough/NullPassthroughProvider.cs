using UnityEngine;

/// <summary>
/// Alternativa utilizada en el Editor o en cualquier plataforma que aún no tenga
/// un proveedor de passthrough real compilado. Mantiene el flujo de la interfaz
/// de usuario funcionando (resaltado de botones, cambio de paneles) sin fallar
/// ni hacer nada en silencio; simplemente registra que el passthrough real no
/// está configurado aquí.
/// </summary>
public class NullPassthroughProvider : IPassthroughProvider
{
    public void Initialize(Camera xrCamera) { }

    public void SetPassthroughEnabled(bool enabled)
    {
        if (enabled)
        {
            Debug.Log("[NullPassthroughProvider] Se **activó** el passthrough, pero no hay PICO_XR, META_XR definidos. Si estás en el editor, todo OK! :) si estás en un dispositivo, asegúrate de haber definido los símbolos de definición de scripting necesarios.");
        }
        else
        {
            Debug.Log("[NullPassthroughProvider] Se **desactivó** el passthrough, pero no hay PICO_XR, META_XR definidos. Si estás en el editor, todo OK! :) si estás en un dispositivo, asegúrate de haber definido los símbolos de definición de scripting necesarios.");
        }
    }
}