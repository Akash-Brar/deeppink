document.addEventListener("DOMContentLoaded", () => {
  const modal = document.getElementById("hostedImagesModal");
  const openBtn = document.getElementById("openHostedImagesBtn");
  const closeBtn = document.getElementById("closeHostedImagesBtn");
  const contentField = document.querySelector('textarea[name="content"]');
  const markdownCheckbox = document.querySelector('input[name="markdown"]');
  const contentTypeField = document.querySelector('[name="contentType"]');

  function closeHostedImagesModal() {
    if (!modal) return;
    modal.classList.remove("active");
    modal.setAttribute("aria-hidden", "true");
  }

  function openHostedImagesModal() {
    if (!modal) return;
    modal.classList.add("active");
    modal.setAttribute("aria-hidden", "false");
  }

  function isImagePostSelected() {
    if (!contentTypeField) return false;

    if (contentTypeField.tagName === "SELECT") {
      return contentTypeField.value === "image";
    }

    const checkedType = document.querySelector('[name="contentType"]:checked');
    if (checkedType) {
      return checkedType.value === "image";
    }

    return contentTypeField.value === "image";
  }

  function updateHostedImageButtonVisibility() {
    if (!openBtn) return;

    const markdownEnabled = !!markdownCheckbox?.checked;
    const imageSelected = isImagePostSelected();

    if (markdownEnabled && !imageSelected) {
      openBtn.style.display = "inline-block";
    } else {
      openBtn.style.display = "none";
      closeHostedImagesModal();
    }
  }

  openBtn?.addEventListener("click", openHostedImagesModal);
  closeBtn?.addEventListener("click", closeHostedImagesModal);

  modal?.addEventListener("click", (event) => {
    if (event.target === modal) {
      closeHostedImagesModal();
    }
  });

  document.querySelectorAll(".insert-markdown-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const markdown = btn.dataset.markdown || "";
      if (!contentField) return;

      const start = contentField.selectionStart ?? contentField.value.length;
      const end = contentField.selectionEnd ?? contentField.value.length;

      const before = contentField.value.slice(0, start);
      const after = contentField.value.slice(end);

      const spacerBefore = before && !before.endsWith("\n") ? "\n" : "";
      const spacerAfter = after && !after.startsWith("\n") ? "\n" : "";

      contentField.value = before + spacerBefore + markdown + spacerAfter + after;

      contentField.focus();

      const cursorPos = (before + spacerBefore + markdown).length;
      contentField.setSelectionRange(cursorPos, cursorPos);

      closeHostedImagesModal();
    });
  });

  document.querySelectorAll(".copy-markdown-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const markdown = btn.dataset.markdown || "";

      try {
        await navigator.clipboard.writeText(markdown);

        const oldText = btn.textContent;
        btn.textContent = "Copied!";

        setTimeout(() => {
          btn.textContent = oldText;
        }, 1200);
      } catch (err) {
        console.error("Copy failed:", err);
      }
    });
  });

  markdownCheckbox?.addEventListener("change", updateHostedImageButtonVisibility);

  contentTypeField?.addEventListener("change", updateHostedImageButtonVisibility);
  document.querySelectorAll('[name="contentType"]').forEach((el) => {
    el.addEventListener("change", updateHostedImageButtonVisibility);
  });

  updateHostedImageButtonVisibility();
});