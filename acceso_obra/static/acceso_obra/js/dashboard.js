"use strict";
const button = document.getElementById("actualizar");
const estado = document.getElementById("estado");
button.addEventListener("click", async () => {
    button.disabled = true;
    estado.textContent = "Actualizando…";
    try {
        const response = await fetch(button.dataset.url, {credentials: "same-origin", cache: "no-store", headers: {Accept: "application/json"}});
        if (response.status === 403 || response.status === 401) throw new Error("Sesión o permisos no válidos. Recarga la página.");
        if (!response.ok) throw new Error("No se pudieron actualizar los indicadores.");
        const data = await response.json();
        document.getElementById("personas").textContent = data.resumen.personas_dentro;
        document.getElementById("vehiculos").textContent = data.resumen.vehiculos_dentro;
        estado.textContent = "Indicadores actualizados.";
    } catch (error) { estado.textContent = error.message; }
    finally { button.disabled = false; }
});
