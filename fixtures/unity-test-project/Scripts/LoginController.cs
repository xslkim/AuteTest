using UnityEngine;
using UnityEngine.UI;

// TASK-0016 防护 0.2 negative test — intentional visual-property write.
public class LoginController : MonoBehaviour
{
    public Image errorIcon;

    public void ShowError()
    {
        // INTENTIONAL VIOLATION: writing .color from source code is a visual write.
        errorIcon.color = Color.red;
    }
}
