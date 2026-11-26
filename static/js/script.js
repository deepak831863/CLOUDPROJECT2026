document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll("[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.dataset.confirm)) {
        event.preventDefault();
      }
    });
  });

  document.querySelectorAll("[data-toggle-password]").forEach(function (button) {
    button.addEventListener("click", function () {
      var field = document.getElementById(button.dataset.togglePassword);
      var showing = field.type === "text";
      field.type = showing ? "password" : "text";
      button.textContent = showing ? "Show" : "Hide";
      button.setAttribute("aria-label", showing ? "Show password" : "Hide password");
    });
  });

  var kindSelect = document.getElementById("file_kind");
  var fileInput = document.getElementById("file");
  var fileLabel = document.getElementById("file-label");
  var fileHelp = document.getElementById("file-help");
  var dropZone = document.getElementById("drop-zone");

  function updateFileRules() {
    if (!kindSelect || !fileInput) return;
    var isImage = kindSelect.value === "profile_image";
    fileInput.accept = isImage ? ".jpg,.jpeg,.png,.webp" : ".pdf,.doc,.docx,.txt";
    fileHelp.textContent = isImage
      ? "JPG, PNG or WEBP · maximum 5 MB"
      : "PDF, DOC, DOCX or TXT · maximum 5 MB";
    fileInput.value = "";
    fileLabel.innerHTML = 'Drop a file here or <em>browse</em>';
  }

  if (kindSelect && fileInput && dropZone) {
    kindSelect.addEventListener("change", updateFileRules);
    fileInput.addEventListener("change", function () {
      if (fileInput.files.length) {
        fileLabel.textContent = fileInput.files[0].name;
      }
    });
    ["dragenter", "dragover"].forEach(function (eventName) {
      dropZone.addEventListener(eventName, function (event) {
        event.preventDefault();
        dropZone.classList.add("drag-over");
      });
    });
    ["dragleave", "drop"].forEach(function (eventName) {
      dropZone.addEventListener(eventName, function (event) {
        event.preventDefault();
        dropZone.classList.remove("drag-over");
      });
    });
    dropZone.addEventListener("drop", function (event) {
      if (event.dataTransfer.files.length) {
        fileInput.files = event.dataTransfer.files;
        fileInput.dispatchEvent(new Event("change"));
      }
    });
  }
});
