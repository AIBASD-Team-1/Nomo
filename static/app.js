// Nomo Web Interface - Vanilla JS + Three.js CAD Viewer

const COPY_FEEDBACK_DURATION_MS = 1800;
const THEME_STORAGE_KEY = "nomo-theme";
const LANGUAGE_STORAGE_KEY = "nomo-language";
const PALETTE_STORAGE_KEY = "nomo-palette";

const TRANSLATIONS = {
    en: {
        languageToggle: "العربية",
        subtitle: "Describe your design in the chat and see it as a 3D model",
        chatTitle: "Chat Window",
        assistantName: "Nomo AI",
        userName: "You",
        greeting: "Hello! Describe your design below to see it as a 3D model.",
        tryLabel: "Try:",
        tableChip: "Kitchen table 160 × 90 cm",
        tablePrompt: "Kitchen table 160 x 90 cm for six people, four legs",
        boxChip: "Box 100 mm",
        boxPrompt: "Box 100 x 100 x 100 mm",
        placeholder: "Enter your prompt here...",
        send: "Send",
        loading: "Thinking…",
        outputTitle: "Output Panel",
        tab3d: "3D View",
        tabTable: "JSON Table",
        tabRaw: "Raw JSON",
        empty3d: "No 3D model yet. Submit a prompt in the chat window to view the 3D model.",
        emptyTable:
            "No response yet. Submit a prompt in the chat window to view the result as a JSON table.",
        tableTitle: "Response JSON Table",
        columnKey: "Key",
        columnType: "Type",
        columnValue: "Value",
        ready: "○ Ready",
        received: "✓ Response received",
        receivedError: "⚠ Response with error",
        copyJson: "Copy JSON",
        copied: "✓ Copied",
        emptyPrompt: "⚠ Please describe your design first.",
        serverError: "⚠ Could not create the model. Please try again.",
        resetView: "Reset View",
        hideEdges: "Hide Edges",
        showEdges: "Show Edges",
        partCount: "Parts:",
        itemCount: "{count} items",
        freeGeometry: "Free geometry",
        freeGeometryHint: "Allow LLM to generate free geometry when no matching template exists",
        chatBadge: "Chat",
        toLight: "Switch to light mode",
        toDark: "Switch to dark mode",
        downloadStl: "Download STL",
        downloadStep: "Download STEP",
        colourBlind: "Colour-blind safe",
    },
    ar: {
        languageToggle: "English",
        subtitle: "اكتب وصف التصميم في نافذة المحادثة وشاهد النتيجة",
        chatTitle: "نافذة المحادثة",
        assistantName: "مساعد نومو",
        userName: "أنت",
        greeting: "مرحبًا! اكتب وصف التصميم أدناه.",
        tryLabel: "جرّب:",
        tableChip: "طاولة مطبخ ١٦٠ × ٩٠ سم",
        tablePrompt: "طاولة مطبخ ١٦٠ × ٩٠ سم لستة أشخاص بأربع أرجل",
        boxChip: "صندوق ١٠٠ مم",
        boxPrompt: "صندوق ١٠٠ × ١٠٠ × ١٠٠ مم",
        placeholder: "اكتب وصفك هنا...",
        send: "إرسال",
        loading: "جارٍ الإنشاء…",
        outputTitle: "لوحة النتائج",
        tab3d: "عرض ثلاثي الأبعاد",
        tabTable: "جدول JSON",
        tabRaw: "JSON خام",
        empty3d: "لا يوجد نموذج بعد. أرسل وصفًا لعرض النموذج.",
        emptyTable: "لا توجد نتيجة بعد. أرسل وصفًا لعرض النتيجة.",
        tableTitle: "جدول النتيجة",
        columnKey: "المفتاح",
        columnType: "النوع",
        columnValue: "القيمة",
        ready: "○ جاهز",
        received: "✓ تم استلام النتيجة",
        receivedError: "⚠ النتيجة تحتوي على خطأ",
        copyJson: "نسخ JSON",
        copied: "✓ تم النسخ",
        emptyPrompt: "⚠ يرجى كتابة وصف التصميم أولًا.",
        serverError: "⚠ تعذّر إنشاء النموذج. حاول مرة أخرى.",
        resetView: "إعادة العرض",
        hideEdges: "إخفاء الحواف",
        showEdges: "إظهار الحواف",
        partCount: "عدد القطع:",
        itemCount: "عدد العناصر: {count}",
        freeGeometry: "هندسة حرة",
        freeGeometryHint: "السماح بإنشاء هندسة حرة عند عدم وجود قالب مناسب",
        chatBadge: "محادثة",
        toLight: "التبديل إلى الوضع الفاتح",
        toDark: "التبديل إلى الوضع الداكن",
        downloadStl: "تنزيل STL",
        downloadStep: "تنزيل STEP",
        colourBlind: "ألوان مناسبة لعمى الألوان",
    },
};

function currentLanguage() {
    return document.documentElement.lang === "ar" ? "ar" : "en";
}

function translate(key) {
    return TRANSLATIONS[currentLanguage()][key];
}

function formatNumber(count) {
    return count.toLocaleString(currentLanguage() === "ar" ? "ar-SA" : "en");
}

// Remembers a setting in this browser; without storage it just won't persist
function remember(key, value) {
    try {
        localStorage.setItem(key, value);
    } catch (storageError) {}
}

document.addEventListener("DOMContentLoaded", () => {
    const root = document.documentElement;
    let viewer;
    try {
        viewer = createViewer(document.getElementById("three-canvas"));
    } catch (webglError) {
        // Without WebGL the chat and the JSON views still work
        console.error("3D view unavailable:", webglError);
        const doNothing = () => {};
        viewer = {
            showParts: doNothing,
            resetCamera: doNothing,
            resize: doNothing,
            setTheme: doNothing,
            toggleEdges: () => true,
        };
    }

    // Theme toggle
    const themeToggle = document.getElementById("theme-toggle");

    function applyTheme(theme) {
        root.setAttribute("data-theme", theme);
        const label = translate(theme === "dark" ? "toLight" : "toDark");
        themeToggle.setAttribute("aria-label", label);
        themeToggle.title = label;
        viewer.setTheme(theme);
    }

    themeToggle.addEventListener("click", () => {
        const nextTheme = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
        applyTheme(nextTheme);
        remember(THEME_STORAGE_KEY, nextTheme);
    });

    // Language switch (English / Arabic)
    const languageToggle = document.getElementById("language-toggle");

    function applyLanguage(language) {
        root.lang = language;
        root.dir = language === "ar" ? "rtl" : "ltr";
        document.querySelectorAll("[data-i18n]").forEach((element) => {
            element.textContent = translate(element.dataset.i18n);
        });
        document.querySelectorAll("[data-i18n-placeholder]").forEach((element) => {
            element.placeholder = translate(element.dataset.i18nPlaceholder);
        });
        document.querySelectorAll("[data-i18n-title]").forEach((element) => {
            element.title = translate(element.dataset.i18nTitle);
        });
        languageToggle.lang = language === "ar" ? "en" : "ar";
        document.querySelector('[data-i18n="tableChip"]').dataset.prompt = translate("tablePrompt");
        document.querySelector('[data-i18n="boxChip"]').dataset.prompt = translate("boxPrompt");
        applyTheme(root.getAttribute("data-theme") === "light" ? "light" : "dark");
        updatePartCount();
    }

    languageToggle.addEventListener("click", () => {
        const nextLanguage = currentLanguage() === "ar" ? "en" : "ar";
        applyLanguage(nextLanguage);
        remember(LANGUAGE_STORAGE_KEY, nextLanguage);
    });

    // Colour-blind safe palette
    const paletteToggle = document.getElementById("palette-toggle");

    function applyPalette(isColourBlindSafe) {
        if (isColourBlindSafe) {
            root.setAttribute("data-palette", "colour-blind");
        } else {
            root.removeAttribute("data-palette");
        }
        paletteToggle.setAttribute("aria-pressed", String(isColourBlindSafe));
    }

    applyPalette(root.getAttribute("data-palette") === "colour-blind");

    paletteToggle.addEventListener("click", () => {
        const isColourBlindSafe = paletteToggle.getAttribute("aria-pressed") !== "true";
        applyPalette(isColourBlindSafe);
        remember(PALETTE_STORAGE_KEY, isColourBlindSafe ? "colour-blind" : "default");
    });

    // Chat elements
    const chatForm = document.getElementById("chat-form");
    const promptInput = document.getElementById("prompt-input");
    const sendButton = document.getElementById("send-btn");
    const sendLabel = sendButton.querySelector("[data-i18n]");
    const chatMessages = document.getElementById("chat-messages");
    const freeGeometryToggle = document.getElementById("free-geometry-toggle");

    // Output elements
    const tabButtons = {
        "3d": document.getElementById("tab-3d"),
        table: document.getElementById("tab-table"),
        raw: document.getElementById("tab-raw"),
    };
    const views = {
        "3d": document.getElementById("three-view"),
        table: document.getElementById("json-table-view"),
        raw: document.getElementById("json-raw-view"),
    };
    const tablePlaceholder = document.getElementById("table-placeholder");
    const tableResults = document.getElementById("table-results");
    const jsonTableBody = document.getElementById("json-table-body");
    const jsonRawCode = document.getElementById("json-raw-code");
    const copyJsonButton = document.getElementById("copy-json-btn");
    const jsonStatusIndicator = document.getElementById("json-status-indicator");
    const downloadButtons = [
        document.getElementById("download-stl-btn"),
        document.getElementById("download-step-btn"),
    ];
    const threePlaceholder = document.getElementById("three-placeholder");
    const threeContainer = document.getElementById("three-container");
    const threePartCount = document.getElementById("three-part-count");
    const toggleEdgesButton = document.getElementById("toggle-wireframe-btn");

    // The design so far, sent back so the AI can refine it
    let currentJsonResponse = null;
    let currentModel = [];
    let currentCode = null;
    let partCount = 0;
    const conversationHistory = [];

    applyLanguage(currentLanguage());

    function switchTab(activeTab) {
        Object.keys(views).forEach((tab) => {
            tabButtons[tab].classList.toggle("active", tab === activeTab);
            views[tab].classList.toggle("active", tab === activeTab);
        });
        if (activeTab === "3d") {
            requestAnimationFrame(viewer.resize);
        }
    }

    Object.keys(tabButtons).forEach((tab) => {
        tabButtons[tab].addEventListener("click", () => switchTab(tab));
    });

    copyJsonButton.addEventListener("click", () => {
        if (!currentJsonResponse) return;
        const jsonText = JSON.stringify(currentJsonResponse, null, 2);
        navigator.clipboard.writeText(jsonText).then(() => {
            copyJsonButton.textContent = translate("copied");
            setTimeout(() => {
                copyJsonButton.textContent = translate("copyJson");
            }, COPY_FEEDBACK_DURATION_MS);
        });
    });

    document.querySelectorAll(".chip").forEach((chip) => {
        chip.addEventListener("click", () => {
            promptInput.value = chip.dataset.prompt;
            promptInput.focus();
        });
    });

    // Enter sends, Shift+Enter makes a new line
    promptInput.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            chatForm.requestSubmit();
        }
    });

    document.getElementById("reset-cam-btn").addEventListener("click", viewer.resetCamera);

    toggleEdgesButton.addEventListener("click", () => {
        const showEdges = viewer.toggleEdges();
        toggleEdgesButton.dataset.i18n = showEdges ? "hideEdges" : "showEdges";
        toggleEdgesButton.textContent = translate(toggleEdgesButton.dataset.i18n);
    });

    chatForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        const promptText = promptInput.value.trim();
        if (!promptText) {
            appendMessage("assistant", translate("emptyPrompt"), true);
            promptInput.focus();
            return;
        }

        appendMessage("user", promptText);
        promptInput.value = "";
        setLoading(true);

        try {
            const response = await fetch("/api/prompt", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    prompt: promptText,
                    conversation: conversationHistory,
                    current_model: currentModel,
                    current_code: currentCode,
                    free_geometry: freeGeometryToggle.checked,
                    language: currentLanguage(),
                }),
            });
            if (!response.ok) {
                throw new Error(`Server returned status ${response.status}`);
            }
            const data = await response.json();
            currentJsonResponse = data;
            renderJson(data);

            if (data.status === "ok") {
                appendMessage("assistant", data.reply);
                // Only completed exchanges become context for the next prompt
                conversationHistory.push({ role: "user", content: promptText });
                conversationHistory.push({ role: "assistant", content: data.reply });
                currentModel = data.result;
                currentCode = data.build123d_code;
                await renderModel(data.layout);
            } else {
                appendMessage("assistant", `${translate("serverError")}\n${data.reply}`, true);
            }
        } catch (error) {
            console.error("Error submitting prompt:", error);
            appendMessage("assistant", translate("serverError"), true);
        } finally {
            setLoading(false);
        }
    });

    function setLoading(isLoading) {
        sendButton.disabled = isLoading;
        promptInput.disabled = isLoading;
        sendButton.classList.toggle("loading", isLoading);
        sendLabel.dataset.i18n = isLoading ? "loading" : "send";
        sendLabel.textContent = translate(sendLabel.dataset.i18n);
        if (!isLoading) {
            promptInput.focus();
        }
    }

    function appendMessage(sender, text, isError = false) {
        const message = document.createElement("div");
        message.className = `message ${sender}-message`;
        message.classList.toggle("error-message", isError);
        message.dir = "auto";

        const senderName = document.createElement("div");
        senderName.className = "message-sender";
        senderName.textContent = translate(sender === "user" ? "userName" : "assistantName");

        // Each line gets its own direction, e.g. an English error in the Arabic interface
        const content = document.createElement("div");
        content.className = "message-content";
        text.split("\n").forEach((line) => {
            const lineElement = createElement("div", "", line);
            lineElement.dir = "auto";
            content.append(lineElement);
        });

        message.append(senderName, content);
        chatMessages.appendChild(message);
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }

    function valueType(value) {
        if (value === null) return "null";
        if (Array.isArray(value)) return "array";
        return typeof value;
    }

    function createElement(tagName, className, text) {
        const element = document.createElement(tagName);
        element.className = className;
        element.textContent = text;
        return element;
    }

    function createValueCell(key, value, type) {
        const cell = document.createElement("td");
        if (value === null) {
            cell.append(createElement("span", "type-tag", "null"));
        } else if (type === "object" || type === "array") {
            if (type === "array") {
                const itemCount = translate("itemCount").replace(
                    "{count}",
                    formatNumber(value.length),
                );
                cell.append(createElement("span", "table-badge", itemCount), " ");
            }
            const codeBlock = createElement(
                "pre",
                "table-code-block",
                JSON.stringify(value, null, 2),
            );
            codeBlock.dir = "ltr";
            cell.append(codeBlock);
        } else if (key === "status") {
            const isSuccess = value === "ok";
            const badgeText = `${isSuccess ? "✓" : "⚠"} ${value}`;
            const badgeClass = `table-badge ${isSuccess ? "success" : "warning"}`;
            cell.append(createElement("span", badgeClass, badgeText));
        } else {
            const code = createElement("code", "", String(value));
            code.dir = "auto";
            cell.append(code);
        }
        return cell;
    }

    function renderJson(data) {
        tablePlaceholder.classList.add("hidden");
        tableResults.classList.remove("hidden");
        jsonTableBody.replaceChildren();
        Object.entries(data).forEach(([key, value]) => {
            const type = valueType(value);
            const row = document.createElement("tr");
            const keyCell = document.createElement("td");
            keyCell.append(createElement("strong", "", key));
            const typeCell = document.createElement("td");
            typeCell.append(createElement("span", "type-tag", type));
            row.append(keyCell, typeCell, createValueCell(key, value, type));
            jsonTableBody.appendChild(row);
        });

        jsonRawCode.textContent = JSON.stringify(data, null, 2);
        jsonStatusIndicator.dataset.i18n = data.status === "ok" ? "received" : "receivedError";
        jsonStatusIndicator.textContent = translate(jsonStatusIndicator.dataset.i18n);
    }

    function updatePartCount() {
        threePartCount.textContent = `${translate("partCount")} ${formatNumber(partCount)}`;
    }

    // Shows the server's meshes of the model, or the empty state without a model
    async function renderModel(layout) {
        downloadButtons.forEach((button) => button.classList.toggle("hidden", !layout));
        if (!layout) {
            threePlaceholder.classList.remove("hidden");
            threeContainer.classList.add("hidden");
            return;
        }
        const response = await fetch(layout.mesh_url);
        if (!response.ok) {
            throw new Error(`Mesh request returned status ${response.status}`);
        }
        const parts = await response.json();
        threePlaceholder.classList.add("hidden");
        threeContainer.classList.remove("hidden");
        switchTab("3d");
        viewer.showParts(parts);
        partCount = layout.solid_count;
        updatePartCount();
    }
});

// ==========================================
// Three.js CAD viewer
// ==========================================
const PART_COLOURS = [0x3b82f6, 0x10b981, 0xf59e0b, 0x8b5cf6, 0xec4899, 0x06b6d4, 0x6366f1];
const DEFAULT_GRID_SIZE = 2000;
const ORBIT_SPEED = 0.008;
const MINIMUM_ZOOM = 20;
const MAXIMUM_ZOOM = 50000;

function createViewer(container) {
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1, 1, 100000);
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(window.devicePixelRatio || 1);
    container.replaceChildren(renderer.domElement);

    scene.add(new THREE.AmbientLight(0xffffff, 0.7));
    const keyLight = new THREE.DirectionalLight(0xffffff, 0.85);
    keyLight.position.set(2000, 3500, 2500);
    const fillLight = new THREE.DirectionalLight(0x94a3b8, 0.4);
    fillLight.position.set(-2000, -1500, 1500);
    scene.add(keyLight, fillLight);

    // CAD Z points up, Three.js Y points up
    const cadGroup = new THREE.Group();
    cadGroup.rotation.x = -Math.PI / 2;
    scene.add(cadGroup);

    let theme = "dark";
    let gridSize = DEFAULT_GRID_SIZE;
    let grid = null;
    let axes = null;
    let showEdges = true;
    const edgeLines = [];
    const target = new THREE.Vector3();
    const orbit = { radius: 1500, theta: Math.PI / 4, phi: Math.PI / 3 };

    function rebuildGrid() {
        scene.remove(grid, axes);
        const lineColour = theme === "light" ? 0x94a3b8 : 0x334155;
        const fineLineColour = theme === "light" ? 0xe2e8f0 : 0x1e293b;
        grid = new THREE.GridHelper(gridSize, 20, lineColour, fineLineColour);
        axes = new THREE.AxesHelper(gridSize / 8);
        scene.add(grid, axes);
    }

    function updateCamera() {
        const offset = new THREE.Vector3().setFromSphericalCoords(
            orbit.radius,
            orbit.phi,
            orbit.theta,
        );
        camera.position.copy(target).add(offset);
        camera.lookAt(target);
    }

    function resetCamera() {
        orbit.theta = Math.PI / 4;
        orbit.phi = Math.PI / 3;
        updateCamera();
    }

    function resize() {
        const width = container.clientWidth;
        const height = container.clientHeight;
        if (width <= 0 || height <= 0) return;
        camera.aspect = width / height;
        camera.updateProjectionMatrix();
        renderer.setSize(width, height);
    }

    function zoom(factor) {
        orbit.radius = Math.min(MAXIMUM_ZOOM, Math.max(MINIMUM_ZOOM, orbit.radius * factor));
        updateCamera();
    }

    // Pointer events cover mouse, pen and touch: one pointer orbits (pans with the
    // right button or Shift), two pointers pinch to zoom
    const pointers = new Map();
    let pinchDistance = 0;

    function currentPinchDistance() {
        const [first, second] = [...pointers.values()];
        return Math.hypot(first.x - second.x, first.y - second.y);
    }

    renderer.domElement.style.touchAction = "none";
    renderer.domElement.addEventListener("contextmenu", (event) => event.preventDefault());
    renderer.domElement.addEventListener("pointerdown", (event) => {
        renderer.domElement.setPointerCapture(event.pointerId);
        pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
        if (pointers.size === 2) pinchDistance = currentPinchDistance();
    });
    renderer.domElement.addEventListener("pointermove", (event) => {
        const previous = pointers.get(event.pointerId);
        if (!previous) return;
        pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
        if (pointers.size === 2) {
            const distance = currentPinchDistance();
            zoom(pinchDistance / distance);
            pinchDistance = distance;
            return;
        }
        const deltaX = event.clientX - previous.x;
        const deltaY = event.clientY - previous.y;
        const isPanning = event.buttons === 2 || event.shiftKey;
        if (isPanning) {
            const panFactor = orbit.radius * 0.0012;
            const right = new THREE.Vector3();
            const up = new THREE.Vector3();
            camera.matrix.extractBasis(right, up, new THREE.Vector3());
            target.addScaledVector(right, -deltaX * panFactor);
            target.addScaledVector(up, deltaY * panFactor);
        } else {
            orbit.theta -= deltaX * ORBIT_SPEED;
            const phi = orbit.phi - deltaY * ORBIT_SPEED;
            orbit.phi = Math.min(Math.PI - 0.05, Math.max(0.05, phi));
        }
        updateCamera();
    });
    const releasePointer = (event) => pointers.delete(event.pointerId);
    renderer.domElement.addEventListener("pointerup", releasePointer);
    renderer.domElement.addEventListener("pointercancel", releasePointer);
    renderer.domElement.addEventListener(
        "wheel",
        (event) => {
            event.preventDefault();
            zoom(event.deltaY > 0 ? 1.1 : 0.9);
        },
        { passive: false },
    );

    function clearParts() {
        cadGroup.children.slice().forEach((mesh) => {
            cadGroup.remove(mesh);
            mesh.geometry.dispose();
            mesh.material.dispose();
            mesh.children.forEach((line) => {
                line.geometry.dispose();
                line.material.dispose();
            });
        });
        edgeLines.length = 0;
    }

    // parts: [{id, vertices: [x, y, z, ...], triangles: [i, j, k, ...]}] from the server
    function showParts(parts) {
        clearParts();
        parts.forEach((part, index) => {
            const geometry = new THREE.BufferGeometry();
            geometry.setAttribute("position", new THREE.Float32BufferAttribute(part.vertices, 3));
            geometry.setIndex(part.triangles);
            geometry.computeVertexNormals();
            const material = new THREE.MeshStandardMaterial({
                color: PART_COLOURS[index % PART_COLOURS.length],
                metalness: 0.15,
                roughness: 0.45,
            });
            const mesh = new THREE.Mesh(geometry, material);
            const edges = new THREE.LineSegments(
                new THREE.EdgesGeometry(geometry, 24),
                new THREE.LineBasicMaterial({ color: 0x0f172a }),
            );
            edges.visible = showEdges;
            edgeLines.push(edges);
            mesh.add(edges);
            cadGroup.add(mesh);
        });

        const bounds = new THREE.Box3().setFromObject(cadGroup);
        const size = bounds.getSize(new THREE.Vector3());
        const largestSize = Math.max(size.x, size.y, size.z, 100);
        bounds.getCenter(target);
        orbit.radius = largestSize * 2.5;
        gridSize = Math.max(1000, Math.ceil((largestSize * 3.5) / 100) * 100);
        rebuildGrid();
        resetCamera();
        resize();
    }

    function setTheme(newTheme) {
        theme = newTheme;
        scene.background = new THREE.Color(theme === "light" ? 0xf8fafc : 0x0f172a);
        rebuildGrid();
    }

    function toggleEdges() {
        showEdges = !showEdges;
        edgeLines.forEach((edges) => {
            edges.visible = showEdges;
        });
        return showEdges;
    }

    window.addEventListener("resize", resize);
    resetCamera();
    renderer.setAnimationLoop(() => renderer.render(scene, camera));

    return { showParts, resetCamera, resize, setTheme, toggleEdges };
}
