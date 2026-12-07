(() => {
  const formsetName = 'session_questions';

  function setNextOrder(row) {
    const orderInput = row.querySelector('input[name$="-order"]');
    const group = document.getElementById(`${formsetName}-group`);
    if (!orderInput || !group) return;

    let highestOrder = -1;
    group.querySelectorAll('input[name$="-order"]').forEach(input => {
      if (input === orderInput) return;
      const currentRow = input.closest('.form-row');
      if (!currentRow || currentRow.classList.contains('empty-form')) return;
      const questionInput = currentRow.querySelector('select[name$="-question"]');
      if (questionInput && !questionInput.value) return;
      const deleteInput = currentRow.querySelector('input[name$="-DELETE"]');
      if (deleteInput && deleteInput.checked) return;

      const value = Number(input.value);
      if (Number.isInteger(value) && value > highestOrder) highestOrder = value;
    });

    orderInput.value = String(highestOrder + 1);
  }

  document.addEventListener('DOMContentLoaded', () => {
    const group = document.getElementById(`${formsetName}-group`);
    if (!group) return;

    group.querySelectorAll('.form-row').forEach(row => {
      if (row.classList.contains('empty-form')) return;
      const questionInput = row.querySelector('select[name$="-question"]');
      const orderInput = row.querySelector('input[name$="-order"]');
      if (questionInput && !questionInput.value && orderInput && orderInput.value === '0') {
        setNextOrder(row);
      }
    });
  });

  document.addEventListener('change', event => {
    const input = event.target;
    if (
      input.name &&
      input.name.startsWith(`${formsetName}-`) &&
      input.name.endsWith('-question')
    ) {
      setNextOrder(input.closest('.form-row'));
    }
  });

  document.addEventListener('formset:added', event => {
    if (event.detail?.formsetName === formsetName) setNextOrder(event.target);
  });
})();
