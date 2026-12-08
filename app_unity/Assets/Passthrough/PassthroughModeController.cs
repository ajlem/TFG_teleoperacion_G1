using UnityEngine;
using UnityEngine.UI;

/// <summary>
/// Controla el conmutador entre el modo Normal y Passthrough: resalta el botón activo,
/// muestra/oculta la interfaz y delega la llamada real al dispositivo al
/// IPassthroughProvider que se haya compilado para esta versión.
///
/// Configuración:
///  - Añadir el script a un GameObject en la escena (p. ej. el XR Origin).
///  - Asignar los distintos botones de la UI (Normal, Passthrough), y otros objetos (p.ej. los que deben ocultarse o mostrarse en cada modo) según haga falta.
/// </summary>
public class PassthroughModeController : MonoBehaviour
{
    public enum Mode { Normal, Passthrough }

    [Header("Cam")]
    [SerializeField] private Camera xrCamera;

    [Header("Botones")]
    [SerializeField] private Button normalButton;
    [SerializeField] private Button passthroughButton;

    [Header("Highlights (indicadores de selección)")]
    [SerializeField] private GameObject normalSelectedHighlight;
    [SerializeField] private GameObject passthroughSelectedHighlight;

    [Header("Ocultos mientras se usa el modo Passthrough")]
    [SerializeField] private GameObject[] hideInPassthrough;

    [Header("Objetos a mantener visibles mientras se usa el modo Passthrough")]
    [SerializeField] private GameObject[] alwaysVisibleInPassthrough;

    public Mode CurrentMode { get; private set; } = Mode.Normal;

    private IPassthroughProvider provider;

    private void Awake()
    {
#if PICO_XR
        provider = new PicoPassthroughProvider();
#elif META_XR
        provider = new MetaPassthroughProvider();
#else
        provider = new NullPassthroughProvider();
#endif
        provider.Initialize(xrCamera != null ? xrCamera : Camera.main);

        if (normalButton != null) normalButton.onClick.AddListener(EnableNormalMode);
        if (passthroughButton != null) passthroughButton.onClick.AddListener(EnablePassthroughMode);
    }

    private void Start()
    {
        // El modo Normal es el estado predeterminado al iniciar la aplicación.
        SetMode(Mode.Normal);
    }

    public void EnableNormalMode() => SetMode(Mode.Normal);

    public void EnablePassthroughMode() => SetMode(Mode.Passthrough);

    private void SetMode(Mode mode)
    {
        CurrentMode = mode;
        bool passthrough = mode == Mode.Passthrough;

        provider.SetPassthroughEnabled(passthrough);

        // Ocultar/mostrar objetos
        foreach (var go in hideInPassthrough)
        {
            if (go == null) continue;

            // 1) UI con CanvasGroup
            var cg = go.GetComponent<CanvasGroup>();
            if (cg != null)
            {
                cg.alpha = passthrough ? 0f : 1f;
                cg.interactable = !passthrough;
                cg.blocksRaycasts = !passthrough;
                continue;
            }

            // 2) Objetos 3D con renderizadores
            var renderers = go.GetComponentsInChildren<Renderer>(true);
            if (renderers.Length > 0)
            {
                foreach (var r in renderers)
                    r.enabled = !passthrough;
            }
            else
            {
                // Alternativa en última instancia pero NO recomendable descomentarla! desactiva scripts, solisiones, etc. dle obkjeto y puede romper la escena.
                // Por fortuna, la mayoría de los objetos de la UI y 3D deberían tener CanvasGroup o Renderer, así que esto solo se usa como último recurso.
                // go.SetActive(!passthrough);
                Debug.LogWarning($"El objeto {go.name} no tiene CanvasGroup ni Renderer: no se puede ocultar correctamente.", go);
            }
        }

        // Objetos "siempre visibles": solo nos aseguramos de que estén activos (deberían estarlo por defecto)
        // Se ha comentado ya que no era necesario y puede causar problemas si los objetos se desactivan por otros motivos, se deja de referencia.
        /*foreach (var go in alwaysVisibleInPassthrough)
        {
            if (go != null)
            {
                // go.SetActive(true); // asegurarse de que estén activos
            }
        }*/

        // Actualizar los resaltados de los botones
        if (normalSelectedHighlight != null) normalSelectedHighlight.SetActive(!passthrough);
        if (passthroughSelectedHighlight != null) passthroughSelectedHighlight.SetActive(passthrough);
    }

    // PICO desactiva automáticamente el see-through de video cuando la aplicación se pausa
    // Meta Quest puede comportarse de manera similar al perder el foco. 
    // Reaplicar al volver a la aplicación si estábamos en modo passthrough.
    private void OnApplicationPause(bool paused)
    {
        if (!paused && CurrentMode == Mode.Passthrough)
        {
            provider.SetPassthroughEnabled(true);
        }
    }
}