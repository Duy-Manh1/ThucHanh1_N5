(() => {
    const token = document.querySelector('meta[name="csrf-token"]')?.content;

    document.querySelectorAll('.avatar-image').forEach((image) => {
        const showLoadedImage = () => image.classList.toggle('is-loaded', image.naturalWidth > 0);
        image.addEventListener('load', showLoadedImage, { once: true });
        image.addEventListener('error', showLoadedImage, { once: true });
        if (image.complete) showLoadedImage();
    });

    const passwordToggle = document.querySelector('[data-password-toggle]');
    if (passwordToggle) {
        const password = document.getElementById(passwordToggle.getAttribute('aria-controls'));
        passwordToggle.hidden = false;
        passwordToggle.addEventListener('click', () => {
            const show = password.type === 'password';
            password.type = show ? 'text' : 'password';
            passwordToggle.textContent = show ? 'Ẩn' : 'Hiện';
            passwordToggle.setAttribute('aria-label', show ? 'Ẩn mật khẩu' : 'Hiện mật khẩu');
        });
    }

    if (token) {
        document.addEventListener('submit', (event) => {
            const form = event.target;
            if (!(form instanceof HTMLFormElement) || form.method.toLowerCase() !== 'post') return;
            if (form.querySelector('input[name="csrf_token"]')) return;

            const input = document.createElement('input');
            input.type = 'hidden';
            input.name = 'csrf_token';
            input.value = token;
            form.appendChild(input);
        }, true);

        const nativeFetch = window.fetch;
        window.fetch = function(url, options = {}) {
            const method = (options.method || 'GET').toUpperCase();
            if (method === 'GET' || method === 'HEAD') return nativeFetch.call(this, url, options);

            const headers = new Headers(options.headers || {});
            if (!headers.has('X-CSRF-Token')) headers.set('X-CSRF-Token', token);
            return nativeFetch.call(this, url, {
                ...options,
                headers
            });
        };
    }

    document.getElementById('admin-attendance-form')?.addEventListener('submit', (event) => {
        const form = event.currentTarget;
        const employee = form.elements.MaNV;
        const option = employee.options[employee.selectedIndex];
        const action = event.submitter?.value === 'out' ? 'Chấm ra' : 'Chấm vào';
        if (!employee.value || !window.confirm(`${action} cho nhân viên:\n${option.text}\n\nXác nhận thực hiện?`)) {
            event.preventDefault();
        }
    });

    document.querySelectorAll('.attendance-confirm').forEach((form) => {
        form.addEventListener('submit', (event) => {
            const panel = document.getElementById('face-attendance');
            const name = panel?.dataset.employeeName || 'Tài khoản hiện tại';
            const code = panel?.dataset.employeeCode || 'Không có mã nhân viên';
            const action = form.dataset.actionLabel || 'Chấm công';
            if (!window.confirm(`${action} cho:\n${name}\nMã nhân viên: ${code}\n\nXác nhận thực hiện?`)) {
                event.preventDefault();
            }
        });
    });

    document.querySelectorAll('[data-select-attendance]').forEach((button) => {
        button.addEventListener('click', () => {
            const selector = document.getElementById('face-action');
            if (selector) {
                selector.value = button.dataset.selectAttendance;
                const scan = document.getElementById('face-scan');
                if (scan && !scan.disabled) {
                    scan.click();
                } else {
                    const fallback = document.getElementById(`attendance-manual-${button.dataset.selectAttendance}`);
                    fallback?.scrollIntoView({ behavior: 'smooth', block: 'center' });
                    fallback?.querySelector('input[name="LyDo"]')?.focus({ preventScroll: true });
                }
            }
        });
    });

    const liveClock = document.getElementById('attendance-live-clock');
    if (liveClock) {
        const updateClock = () => {
            liveClock.textContent = new Intl.DateTimeFormat('vi-VN', {
                timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false
            }).format(new Date());
        };
        updateClock();
        window.setInterval(updateClock, 1000);
    }

    const sectionPage = document.querySelector('[data-page-sections]');
    const pageHeading = sectionPage?.querySelector(':scope > .page-heading');
    const sectionTitles = sectionPage?.querySelectorAll(':scope > .panel > .panel-head h2');
    if (pageHeading && sectionTitles.length >= 4) {
        const index = document.createElement('details');
        index.className = 'page-sections';
        const summary = document.createElement('summary');
        summary.textContent = 'Các mục trên trang';
        const links = document.createElement('nav');
        links.setAttribute('aria-label', 'Các mục trên trang');
        sectionTitles.forEach((title, position) => {
            if (!title.id) title.id = `page-section-${position + 1}`;
            title.tabIndex = -1;
            const link = document.createElement('a');
            link.href = `#${title.id}`;
            link.textContent = title.textContent.trim();
            link.addEventListener('click', () => { index.open = false; });
            links.append(link);
        });
        index.append(summary, links);
        pageHeading.after(index);
    }
    document.querySelectorAll('.table-wrap').forEach(region => {
        const table = region.querySelector('table');
        if (!table) return;
        const heading = region.closest('.panel, .report-surface')?.querySelector('h2, h3');
        region.setAttribute('role', 'region');
        region.setAttribute('aria-label', heading?.textContent.trim() || 'Bảng dữ liệu');
        const update = () => {
            if (region.scrollWidth > region.clientWidth + 1) region.tabIndex = 0;
            else region.removeAttribute('tabindex');
        };
        const observer = new ResizeObserver(update);
        observer.observe(region);
        observer.observe(table);
        update();
    });

    const menu = document.querySelector('.menu-toggle');
    if (!menu) return;

    const sidebar = document.getElementById('primary-navigation');
    const content = document.getElementById('main-content');
    const skip = document.querySelector('.skip-link');
    const close = sidebar.querySelector('.nav-close');
    const backdrop = document.querySelector('.nav-backdrop');
    const mobile = window.matchMedia('(max-width: 760px)');
    const setMenu = (open, restoreFocus = false) => {
        const isOpen = mobile.matches && open;
        document.body.classList.toggle('nav-open', isOpen);
        menu.setAttribute('aria-expanded', String(isOpen));
        menu.setAttribute('aria-label', isOpen ? 'Đóng điều hướng' : 'Mở điều hướng');
        sidebar.inert = mobile.matches && !isOpen;
        content.inert = isOpen;
        skip.inert = isOpen;
        backdrop.hidden = !isOpen;
        if (isOpen) close.focus({ preventScroll: true });
        else if (restoreFocus && mobile.matches) menu.focus();
    };
    const closeMenu = () => setMenu(false, true);
    menu.addEventListener('click', () => setMenu(true));
    close.addEventListener('click', closeMenu);
    backdrop.addEventListener('click', closeMenu);
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && document.body.classList.contains('nav-open')) closeMenu();
    });
    mobile.addEventListener('change', () => setMenu(false));
    setMenu(false);
})();
