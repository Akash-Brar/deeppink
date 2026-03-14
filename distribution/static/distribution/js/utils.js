

export function showToast(message, duration = 3000) {
    // Does a toast like in android studio for any like messages we need
    const container = document.getElementById('toast-container');
    if (!container) return;

    // Creating a toast element
    const toast = document.createElement('div');
    toast.classList.add('toast-msg');
    toast.innerText = message;

    container.appendChild(toast);

    // Animate the showing
    // Request animation frame so that it gets rendered before animating
    requestAnimationFrame(() => {
    toast.classList.add('show');
    });

    // Start the css fadeout
    setTimeout(() => {
    toast.classList.remove('show');

    // Since we have a css fade out transition for toast-msg elements we just wait for that and remove it
    setTimeout(() => {
        toast.remove();
    }, 300); 

    }, duration);
}

export async function copyText(text) {

    if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return;
    }

    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
}