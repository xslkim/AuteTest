// AUTOAGENT_ALLOW_VISUAL: demo — this file intentionally writes a visual
// property; the exemption marker tells 防护 0.2 to skip auditing it.
using UnityEngine;
using UnityEngine.UI;

public class ThemeController : MonoBehaviour
{
    public Image background;

    public void ApplyDarkTheme()
    {
        background.color = Color.black;
    }
}
