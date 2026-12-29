"use strict";
document.querySelectorAll("[data-password-toggle]").forEach((button) => {
    const password = document.getElementById(button.getAttribute("aria-controls"));
    if (!password) return;
    button.hidden = false;
    button.addEventListener("click", () => {
        const visible = password.type === "password";
        password.type = visible ? "text" : "password";
        button.textContent = visible ? "Ocultar" : "Mostrar";
        button.setAttribute("aria-pressed", String(visible));
    });
});
