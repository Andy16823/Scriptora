window.skriptoraMathState = "pending";

function reportMathError(error) {
    window.skriptoraMathState = "error: " + String(error);
    for (const source of document.querySelectorAll(".math-source")) {
        source.className = "math-error";
        source.textContent = "Math rendering failed: " + String(error) + " — " + source.textContent;
    }
    window.dispatchEvent(new Event("skriptora-math-finished"));
}

(async function () {
    const timeout = setTimeout(() => reportMathError("Timed out."), 30000);
    try {
        if (!window.MathJax || !MathJax.startup || !MathJax.startup.promise) {
            throw new Error("Could not load MathJax.");
        }
        await MathJax.startup.promise;
        if (window.skriptoraMathState !== "pending") return;
        document.head.appendChild(MathJax.svgStylesheet());
        for (const source of document.querySelectorAll(".math-source")) {
            const text = source.textContent;
            const latex = source.dataset.multiline === "true"
                ? "\\begin{gathered}\n" + text + "\n\\end{gathered}"
                : text;
            const output = await MathJax.tex2svgPromise(latex, {
                display: source.dataset.display === "true"
            });
            if (window.skriptoraMathState !== "pending") return;
            const error = output.querySelector('[data-mml-node="merror"]');
            if (error) {
                source.className = "math-error";
                source.textContent = "LaTeX error: " + (error.getAttribute("data-mjx-error") || "Invalid formula")
                    + " — " + text;
            } else {
                source.replaceWith(output);
            }
        }
        if (window.skriptoraMathState === "pending") {
            window.skriptoraMathState = "ready";
            window.dispatchEvent(new Event("skriptora-math-finished"));
        }
    } catch (error) {
        reportMathError(error);
    } finally {
        clearTimeout(timeout);
    }
})();
