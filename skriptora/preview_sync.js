// Map source lines to rendered block positions; MathJax and images can change layout later.
(function () {
    let line = 0;
    let lineCount = 1;

    function sync() {
        const anchors = Array.from(document.querySelectorAll(".source-anchor"));
        if (!anchors.length || line <= 0) {
            window.scrollTo(0, 0);
            return;
        }
        let previous = {line: 0, top: 0};
        const points = anchors.map(anchor => ({
            line: Number(anchor.dataset.line),
            top: anchor.getBoundingClientRect().top + window.scrollY
        }));
        points.push({line: lineCount, top: document.documentElement.scrollHeight});
        for (const point of points) {
            if (point.line >= line) {
                const fraction = point.line === previous.line ? 0
                    : (line - previous.line) / (point.line - previous.line);
                window.scrollTo(0, previous.top + fraction * (point.top - previous.top));
                return;
            }
            previous = point;
        }
    }

    window.skriptoraScrollToLine = function (newLine, totalLines) {
        line = newLine;
        lineCount = totalLines;
        sync();
    };
    window.addEventListener("skriptora-math-finished", sync);
    document.addEventListener("load", sync, true);
})();
