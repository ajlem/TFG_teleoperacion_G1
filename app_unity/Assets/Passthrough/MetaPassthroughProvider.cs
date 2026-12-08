using UnityEngine;
using UnityEngine.XR.ARFoundation;
#if META_XR
#endif

/// <summary>
/// Passthrough para dispositivos Meta Quest utilizando el paquete OpenXR+Meta de Unity
/// (basado en AR Foundation), de manewra que no se necesita un SDK específico de Meta :)
///
/// Requiere:
///  - Paquete "com.unity.xr.meta-openxr" instalado
///  - Símbolo de definición de scripting "META_XR" agregado en Project Settings > Player > Scripting Define Symbols
///  - Una AR Session en la escena
///  - Un componente AR Camera Manager en la cámara principal del XR Origin
///  - Grupos de características de OpenXR (Android) > Meta Quest > "Camera (Passthrough)" habilitado
///  - Vulkan como API de gráficos
/// </summary>
public class MetaPassthroughProvider : IPassthroughProvider
{
    private Camera camera;
    private ARCameraManager arCameraManager;
    private CameraClearFlags originalClearFlags;
    private Color originalBackground;

    public void Initialize(Camera xrCamera)
    {
        camera = xrCamera;
        if (camera != null)
        {
            originalClearFlags = camera.clearFlags;
            originalBackground = camera.backgroundColor;

            arCameraManager = camera.GetComponent<ARCameraManager>();
            if (arCameraManager == null)
            {
                arCameraManager = camera.gameObject.AddComponent<ARCameraManager>();
            }
            arCameraManager.enabled = false; // desactivado por defecto, el controlador lo activa
        }
    }

    public void SetPassthroughEnabled(bool enabled)
    {
        if (arCameraManager != null)
        {
            arCameraManager.enabled = enabled;
        }
        ApplyCameraBackground(enabled);
    }

    private void ApplyCameraBackground(bool passthroughEnabled)
    {
        if (camera == null) return;
        if (passthroughEnabled)
        {
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.backgroundColor = new Color(0f, 0f, 0f, 0f); // completamente transparente
        }
        else
        {
            camera.clearFlags = originalClearFlags;
            camera.backgroundColor = originalBackground;
        }
    }
}