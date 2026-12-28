"use strict";
(() => {
    const $ = id => document.getElementById(id);
    const root = $("movimientos-app");
    const list = $("lista-movimientos");
    const status = $("estado-movimientos");
    const refresh = $("recargar-movimientos");
    const search = $("buscar-movimiento");
    const type = $("tipo-movimiento");
    const state = $("estado-filtro");
    const summary = $("resumen-movimientos");
    const active = root.dataset.mode === "activos";
    let records = [], busy = false, expanded = null, loading = false;
    const labels = {
        personas_dentro: "Personas registradas dentro",
        vehiculos_dentro: "Vehículos registrados dentro",
        ingresos_personas: "Ingresos de personas",
        salidas_personas: "Salidas de personas",
        ingresos_vehiculos: "Ingresos de vehículos",
        salidas_vehiculos: "Salidas de vehículos"
    };
    const normalize = v => String(v ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[.\-\s]/g, "");
    const zone = {timeZone: "America/Santiago"};
    const day = new Intl.DateTimeFormat("es-CL", {...zone, day: "2-digit", month: "2-digit", year: "numeric"});
    const hour = new Intl.DateTimeFormat("es-CL", {...zone, hour: "2-digit", minute: "2-digit", hour12: false});
    const date = v => v ? new Date(v).toLocaleString("es-CL", {...zone, hour12: false}) : "—";

    function entryLabel(v) {
        if (!v) return "Entrada —";
        const d = new Date(v);
        if (Number.isNaN(d.getTime())) return "Entrada —";
        return "Entrada " + (day.format(d) === day.format(new Date()) ? "" : day.format(d) + " · ") + hour.format(d);
    }

    function node(tag, text, cls) {
        const n = document.createElement(tag);
        n.textContent = text ?? "";
        if (cls) n.className = cls;
        return n;
    }

    function icon(person) {
        const ns = "http://www.w3.org/2000/svg";
        const svg = document.createElementNS(ns, "svg");
        svg.setAttribute("viewBox", "0 0 24 24");
        svg.setAttribute("fill", "none");
        svg.setAttribute("stroke", "currentColor");
        svg.setAttribute("stroke-width", "1.8");
        svg.setAttribute("stroke-linecap", "round");
        svg.setAttribute("stroke-linejoin", "round");
        svg.setAttribute("aria-hidden", "true");
        svg.setAttribute("focusable", "false");
        const path = document.createElementNS(ns, "path");
        path.setAttribute("d", person
            ? "M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z"
            : "M5 17h14M5 17v2m14-2v2M3 10l2-5a2 2 0 0 1 2-1h10a2 2 0 0 1 2 1l2 5M3 10h18v7H3zM6 13h2m8 0h2");
        svg.append(path);
        return svg;
    }

    function lock(v) {
        busy = v;
        refresh.disabled = v;
        for (const b of list.querySelectorAll(".movimiento-salida")) b.disabled = v;
    }

    function setExpanded(item, value) {
        item.row.classList.toggle("is-open", value);
        item.trigger.setAttribute("aria-expanded", String(value));
        item.detail.hidden = !value;
    }

    function toggle(item) {
        if (expanded === item) {
            setExpanded(item, false);
            expanded = null;
            return;
        }
        if (expanded) setExpanded(expanded, false);
        setExpanded(item, true);
        expanded = item;
    }

    const capitalized = value => value ? String(value).charAt(0).toUpperCase() + String(value).slice(1) : "—";

    function recordItem(r, index) {
        const person = r.tipo_movimiento === "persona";
        const title = (person ? r.nombre : r.patente) || "Sin identificación";
        const recordType = person ? capitalized(r.tipo_persona) : capitalized(r.tipo_vehiculo_display);
        const inside = r.estado === "dentro";
        const row = node("li", "", "movimiento-registro");
        const trigger = node("button", "", "movimiento-fila");
        trigger.type = "button";
        trigger.id = "movimiento-fila-" + index;
        trigger.setAttribute("aria-expanded", "false");
        trigger.setAttribute("aria-controls", "movimiento-detalle-" + index);
        const symbol = node("span", "", "movimiento-icono");
        symbol.append(icon(person));
        const main = node("span", "", "movimiento-info");
        main.append(node("strong", title, "movimiento-nombre"),
            node("span", recordType + " · " + entryLabel(r.fecha_hora_entrada), "movimiento-subtitulo"));
        const badge = node("span", inside ? "Dentro" : "Fuera", "movimiento-badge " + (inside ? "dentro" : "fuera"));
        const chevron = node("span", "", "movimiento-chevron");
        chevron.setAttribute("aria-hidden", "true");
        trigger.append(symbol, main, badge, chevron);

        const detail = node("div", "", "movimiento-detalle");
        detail.id = "movimiento-detalle-" + index;
        detail.setAttribute("role", "region");
        detail.setAttribute("aria-labelledby", trigger.id);
        detail.hidden = true;
        const dl = node("dl", "", "movimiento-datos");
        const fields = [
            ...(person ? [["Identificación", r.identificacion]] : [["Patente", r.patente], ["Conductor", r.conductor]]),
            ["Empresa", r.empresa],
            ["Tipo", recordType],
            ["Motivo", r.motivo_visita_display],
            ["Entrada", date(r.fecha_hora_entrada)],
            ["Salida", date(r.fecha_hora_salida)],
            ["Guardia de entrada", r.guardia_entrada],
            ["Guardia de salida", r.guardia_salida],
            ["Autorizado por", r.autorizado_por],
            ["Verificación", person ? r.metodo_verificacion : "manual"]
        ];
        if (r.comentario) fields.push(["Comentario", r.comentario]);
        for (const [label, value] of fields) {
            dl.append(node("dt", label), node("dd", value || "—"));
        }
        detail.append(dl);
        if (active && inside) {
            const b = node("button", "Registrar salida", "btn btn-primary w-100 movimiento-salida");
            b.type = "button";
            b.disabled = busy;
            b.setAttribute("aria-label", "Registrar salida de " + title);
            b.addEventListener("click", () => exit(r, title));
            detail.append(b);
        }
        const item = {row, trigger, detail};
        trigger.addEventListener("click", () => toggle(item));
        row.append(trigger, detail);
        return row;
    }

    function render() {
        expanded = null;
        list.replaceChildren();
        if (loading) return;
        const q = normalize(search.value);
        const selected = type.querySelector("input:checked")?.value || "";
        const filtered = records.filter(r =>
            (!selected || r.tipo_movimiento === selected) &&
            (!state || !state.value || r.estado === state.value) &&
            (!q || [r.nombre, r.identificacion, r.patente, r.conductor, r.empresa].some(v => normalize(v).includes(q))));
        if (!filtered.length) {
            list.append(node("p", "No hay movimientos que coincidan.", "muted movimiento-vacio"));
            return;
        }
        let index = 0;
        for (const [kind, label] of [["persona", "Personas"], ["vehiculo", "Vehículos"]]) {
            const rows = filtered.filter(r => r.tipo_movimiento === kind);
            if (!rows.length) continue;
            const section = node("section", "", "movimiento-grupo");
            const heading = node("h2", label + " (" + rows.length + ")", "movimiento-grupo-titulo");
            heading.id = "movimiento-grupo-" + kind;
            section.setAttribute("aria-labelledby", heading.id);
            const ul = node("ul", "", "movimiento-registros");
            for (const r of rows) ul.append(recordItem(r, index++));
            section.append(heading, ul);
            list.append(section);
        }
    }

    async function request(url, options = {}) {
        const res = await fetch(url, {credentials: "same-origin", cache: "no-store", ...options});
        if (res.status === 403 || res.status === 401) throw Error("Sesión o permiso inválido. Vuelve a iniciar sesión.");
        return {res, data: await res.json()};
    }

    async function load(message = "") {
        loading = true;
        records = [];
        expanded = null;
        list.replaceChildren();
        summary.replaceChildren();
        status.textContent = "Consultando movimientos…";
        try {
            const {res, data} = await request(root.dataset.url);
            if (!res.ok || !data.exitoso) throw Error("No se pudieron consultar los movimientos.");
            records = [...data.personas, ...data.vehiculos].sort((a, b) => new Date(b.fecha_hora_entrada) - new Date(a.fecha_hora_entrada));
            for (const [k, v] of Object.entries(data.resumen)) {
                if (!labels[k]) continue;
                const metric = node("div", "", "movimiento-metrica");
                const label = node("div", labels[k], "small muted");
                metric.append(label, node("strong", String(v), "number"));
                summary.append(metric);
            }
            $("fecha-movimientos").textContent = active ? "Ingresos sin salida, incluyendo días anteriores." : "Fecha local: " + data.fecha;
            loading = false;
            render();
            status.textContent = message || "Movimientos actualizados.";
        } catch (e) {
            records = [];
            expanded = null;
            list.replaceChildren();
            status.textContent = (message ? message + " " : "") + e.message;
        } finally {
            loading = false;
        }
    }

    async function exit(r, title) {
        if (busy || !window.confirm("¿Confirmar salida de " + title + "?")) return;
        lock(true);
        let message;
        try {
            const {res, data} = await request(r.tipo_movimiento === "persona" ? root.dataset.persona : root.dataset.vehiculo, {
                method: "POST",
                headers: {"Content-Type": "application/json", "X-CSRFToken": root.querySelector('[name=csrfmiddlewaretoken]').value},
                body: JSON.stringify({registro_id: r.id})
            });
            message = res.ok && data.exitoso ? "Salida registrada correctamente." : ({
                salida_ya_registrada: "La salida ya estaba registrada.",
                registro_no_encontrado: "Registro no encontrado.",
                reintentar: "Conflicto temporal. Comprueba el estado antes de reintentar."
            }[data.codigo] || "No se pudo registrar la salida.");
        } catch (e) {
            message = "No se pudo confirmar el resultado. " + e.message + " Comprueba el estado antes de reintentar.";
        }
        try {
            await load(message);
        } finally {
            lock(false);
            refresh.focus({preventScroll: true});
        }
    }

    async function reload() {
        if (busy) return;
        lock(true);
        try { await load(); } finally { lock(false); }
    }
    search.addEventListener("input", render);
    type.addEventListener("change", render);
    if (state) state.addEventListener("change", render);
    refresh.addEventListener("click", reload);
    reload();
})();
