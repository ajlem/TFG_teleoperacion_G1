using UnityEngine;

/// <summary>
/// Contrato / interfaz común para cualquier implementación de passthrough específica del dispositivo.
/// </summary>
public interface IPassthroughProvider
{
    /// <summary>Se llama para inicializar.</summary>
    void Initialize(Camera xrCamera);

    /// <summary>Activar/desactivar passthrough.</summary>
    void SetPassthroughEnabled(bool enabled);
}