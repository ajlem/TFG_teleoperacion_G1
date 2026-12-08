using UnityEngine;

#if PICO_XR
using Unity.XR.PXR;
#endif

/// <summary>
/// Passthrough (Video See-Through) para PICO utilizando el PICO Unity Integration SDK.
///
/// Requiere:
///  - PICO Unity Integration SDK instalado
///  - "PICO_XR" agregado en Project Settings > Player > Scripting Define Symbols
///  - Permiso de cámara en el manifiesto de Android: android.permission.CAMERA
///  - Post-procesamiento desactivado en la escena/cámara mientras el passthrough está activo
/// </summary>
public class PicoPassthroughProvider : IPassthroughProvider
{
    private Camera camera;
    private CameraClearFlags originalClearFlags;
    private Color originalBackground;

    public void Initialize(Camera xrCamera)
    {
        camera = xrCamera;
        if (camera != null)
        {
            originalClearFlags = camera.clearFlags;
            originalBackground = camera.backgroundColor;
        }

#if PICO_XR && UNITY_ANDROID
        if (!UnityEngine.Android.Permission.HasUserAuthorizedPermission(UnityEngine.Android.Permission.Camera))
        {
            UnityEngine.Android.Permission.RequestUserPermission(UnityEngine.Android.Permission.Camera);
        }
#endif
    }

    public void SetPassthroughEnabled(bool enabled)
    {
#if PICO_XR
        PXR_Manager.EnableVideoSeeThrough = enabled;
#else
        Debug.LogWarning("[PicoPassthroughProvider] El símbolo de definición PICO_XR no está configurado!!! " +
                          " Pon el símbolo en Player Settings > Scripting Define Symbols para habilitar el passthrough de PICO.");
#endif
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