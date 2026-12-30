const sidebar = document.getElementById('sidebar');
const mainArea = document.querySelector('.main-area');
const sidebarToggle = document.getElementById('sidebarToggle');
const themeToggle = document.getElementById('themeToggle');

sidebarToggle?.addEventListener('click', () => {
  sidebar?.classList.toggle('collapsed');
  mainArea?.classList.toggle('expanded');
});

const savedTheme = localStorage.getItem('sacco-theme');
if (savedTheme === 'dark') document.body.classList.add('dark');

themeToggle?.addEventListener('click', () => {
  document.body.classList.toggle('dark');
  localStorage.setItem('sacco-theme', document.body.classList.contains('dark') ? 'dark' : 'light');
});

document.querySelectorAll('form').forEach((form) => {
  form.addEventListener('submit', (event) => {
    const submit = form.querySelector('button[type="submit"], input[type="submit"]');
    if (!submit || submit.disabled) return;
    submit.classList.add('is-loading');
  });
});

const fileInput = document.querySelector('input[type="file"]');
const dropzone = document.querySelector('.upload-dropzone');
if (fileInput && dropzone) {
  const preview = document.createElement('div');
  preview.className = 'selected-file-list';
  dropzone.insertAdjacentElement('afterend', preview);

  const updateFiles = () => {
    preview.replaceChildren();
    Array.from(fileInput.files || []).forEach((file) => {
      const item = document.createElement('div');
      item.className = 'selected-file-item';
      const name = document.createElement('span');
      name.textContent = file.name;
      const size = document.createElement('span');
      size.textContent = file.size < 1048576 ? `${Math.ceil(file.size / 1024)} KB` : `${(file.size / 1048576).toFixed(1)} MB`;
      item.append(name, size);
      preview.append(item);
    });
  };

  fileInput.addEventListener('change', updateFiles);
  ['dragenter', 'dragover'].forEach((eventName) => dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropzone.classList.add('is-dragging');
  }));
  ['dragleave', 'drop'].forEach((eventName) => dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropzone.classList.remove('is-dragging');
  }));

  dropzone.addEventListener('drop', (event) => {
    if (!fileInput.multiple && event.dataTransfer?.files?.length) {
      const transfer = new DataTransfer();
      transfer.items.add(event.dataTransfer.files[0]);
      fileInput.files = transfer.files;
      updateFiles();
    }
  });
}

const searchInputs = Array.from(document.querySelectorAll('input[type="search"], input[name="q"]'));
if (searchInputs.length) {
  const datalist = document.createElement('datalist');
  datalist.id = 'name-search-suggestions';
  document.body.appendChild(datalist);
  searchInputs.forEach((input) => {
    input.setAttribute('list', datalist.id);
    input.setAttribute('aria-controls', datalist.id);
  });
  let suggestionTimer;
  searchInputs.forEach((input) => {
    input.addEventListener('change', () => {
      if (input.classList.contains('global-search')) {
        const value = input.value.trim();
        const selected = Array.from(datalist.options).some((option) => option.value === value);
        if (selected) {
          input.form?.requestSubmit();
        }
      }
    });
    input.addEventListener('input', () => {
      window.clearTimeout(suggestionTimer);
      const query = input.value.trim();
      if (query.length < 1) {
        datalist.replaceChildren();
        return;
      }
      suggestionTimer = window.setTimeout(async () => {
        try {
          const response = await fetch(`/search/suggestions/?q=${encodeURIComponent(query)}`, {headers: {'X-Requested-With': 'XMLHttpRequest'}});
          if (!response.ok) return;
          const data = await response.json();
          datalist.replaceChildren(...(data.suggestions || []).map((name) => {
            const option = document.createElement('option');
            option.value = name;
            return option;
          }));
        } catch (_) {
          datalist.replaceChildren();
        }
      }, 120);
    });
  });
}

document.addEventListener('keydown', (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault();
    document.querySelector('.global-search')?.focus();
  }
});
