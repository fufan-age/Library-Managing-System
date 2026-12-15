for (const form of document.querySelectorAll("[data-bulk-selection]")) {
    const controls = Array.from(form.elements);
    const rows = controls.filter(control => control.name === "selected_ids");
    const selectAll = controls.find(control => control.hasAttribute("data-select-all"));
    const count = form.querySelector("[data-selection-count]");
    const buttons = form.querySelectorAll("button[type=submit]");
    const unit = form.dataset.selectionUnit || "项";

    function update() {
        const selectedCount = rows.filter(row => row.checked).length;
        count.textContent = `已选 ${selectedCount} ${unit}`;
        selectAll.checked = selectedCount > 0 && selectedCount === rows.length;
        selectAll.indeterminate = selectedCount > 0 && selectedCount < rows.length;
        for (const button of buttons) {
            button.disabled = selectedCount === 0;
        }
    }

    selectAll.addEventListener("change", () => {
        rows.forEach(row => { row.checked = selectAll.checked; });
        update();
    });
    rows.forEach(row => row.addEventListener("change", update));
    form.addEventListener("submit", event => {
        const message = event.submitter?.dataset.confirm || form.dataset.confirm;
        if (message && !window.confirm(message)) event.preventDefault();
    });
    update();
}
