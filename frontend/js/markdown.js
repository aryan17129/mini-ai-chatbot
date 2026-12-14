/**
 * Lightweight, XSS-safe Markdown renderer with streaming code-block support.
 */
window.MarkdownRenderer = (function () {
  function escapeHtml(str) {
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function sanitizeUrl(url) {
    const trimmed = url.trim();
    if (/^https?:\/\//i.test(trimmed)) {
      return trimmed;
    }
    return "#";
  }

  function formatInline(text) {
    const inlineCodes = [];
    let out = text.replace(/`([^`\n]+)`/g, (_, code) => {
      const idx = inlineCodes.length;
      inlineCodes.push(`<code class="inline-code">${escapeHtml(code)}</code>`);
      return `\u0000ICODE${idx}\u0000`;
    });

    out = escapeHtml(out);

    // Links [label](url)
    out = out.replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_, label, url) => {
      const safeUrl = escapeHtml(sanitizeUrl(url));
      return `<a href="${safeUrl}" target="_blank" rel="noopener noreferrer">${label}</a>`;
    });

    // Bold & Italic
    out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    out = out.replace(/__([^_]+)__/g, "<strong>$1</strong>");
    out = out.replace(/(^|[\s(])\*([^*\n]+)\*(?=[\s).,!?:;]|$)/g, "$1<em>$2</em>");

    // Restore inline code tokens
    out = out.replace(/\u0000ICODE(\d+)\u0000/g, (_, i) => inlineCodes[Number(i)]);
    return out;
  }

  function buildCodeBlockHtml(lang, code) {
    const safeLang = escapeHtml((lang || "text").trim());
    const safeCode = escapeHtml(code.replace(/\n$/, ""));
    return (
      `<div class="code-block">` +
      `<div class="code-block-header">` +
      `<span>${safeLang}</span>` +
      `<button type="button" class="code-copy-btn" data-action="copy-code">Copy</button>` +
      `</div>` +
      `<pre><code>${safeCode}</code></pre>` +
      `</div>`
    );
  }

  function render(markdownText) {
    if (!markdownText) return "";

    const codeBlocks = [];
    // Handle closed fenced code blocks first
    let working = markdownText.replace(/```([^\n]*)\n([\s\S]*?)```/g, (_, lang, code) => {
      const idx = codeBlocks.length;
      codeBlocks.push(buildCodeBlockHtml(lang, code));
      return `\n\u0000CBLOCK${idx}\u0000\n`;
    });

    // Handle an unclosed fenced code block gracefully during live streaming
    working = working.replace(/```([^\n]*)\n([\s\S]*)$/, (_, lang, code) => {
      const idx = codeBlocks.length;
      codeBlocks.push(buildCodeBlockHtml(lang, code));
      return `\n\u0000CBLOCK${idx}\u0000\n`;
    });

    const lines = working.split(/\r?\n/);
    const htmlParts = [];
    let listType = null; // "ul" | "ol"
    let quoteLines = [];
    let paragraphLines = [];

    function flushParagraph() {
      if (paragraphLines.length > 0) {
        htmlParts.push(`<p>${paragraphLines.map(formatInline).join("<br>")}</p>`);
        paragraphLines = [];
      }
    }

    function flushList() {
      if (listType) {
        htmlParts.push(`</${listType}>`);
        listType = null;
      }
    }

    function flushQuote() {
      if (quoteLines.length > 0) {
        htmlParts.push(`<blockquote><p>${quoteLines.map(formatInline).join("<br>")}</p></blockquote>`);
        quoteLines = [];
      }
    }

    for (const rawLine of lines) {
      const trimmed = rawLine.trim();

      const blockMatch = trimmed.match(/^\u0000CBLOCK(\d+)\u0000$/);
      if (blockMatch) {
        flushParagraph();
        flushList();
        flushQuote();
        htmlParts.push(codeBlocks[Number(blockMatch[1])]);
        continue;
      }

      if (!trimmed) {
        flushParagraph();
        flushList();
        flushQuote();
        continue;
      }

      const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
      if (headingMatch) {
        flushParagraph();
        flushList();
        flushQuote();
        const level = headingMatch[1].length;
        htmlParts.push(`<h${level}>${formatInline(headingMatch[2])}</h${level}>`);
        continue;
      }

      const quoteMatch = rawLine.match(/^\s*>\s?(.*)$/);
      if (quoteMatch) {
        flushParagraph();
        flushList();
        quoteLines.push(quoteMatch[1]);
        continue;
      }
      flushQuote();

      const ulMatch = rawLine.match(/^\s*[-*]\s+(.+)$/);
      if (ulMatch) {
        flushParagraph();
        if (listType !== "ul") {
          flushList();
          listType = "ul";
          htmlParts.push("<ul>");
        }
        htmlParts.push(`<li>${formatInline(ulMatch[1])}</li>`);
        continue;
      }

      const olMatch = rawLine.match(/^\s*\d+\.\s+(.+)$/);
      if (olMatch) {
        flushParagraph();
        if (listType !== "ol") {
          flushList();
          listType = "ol";
          htmlParts.push("<ol>");
        }
        htmlParts.push(`<li>${formatInline(olMatch[1])}</li>`);
        continue;
      }

      flushList();
      paragraphLines.push(rawLine);
    }

    flushParagraph();
    flushList();
    flushQuote();

    return htmlParts.join("");
  }

  return { render };
})();
