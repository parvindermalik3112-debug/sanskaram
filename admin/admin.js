'use strict';

(function () {
    const state = {
        user: null,
        activeTab: 'overview',
        categories: [],
        peoplePage: 1,
        peopleSearch: '',
        peopleCat: '',
        docsPage: 1,
        docsSearch: '',
        docsCat: '',
        assignPage: 1,
        assignSearch: '',
        assignType: '',
        newsPage: 1,
        newsSearch: '',
        msgStatus: '',
    };

    const $ = (id) => document.getElementById(id);

    function esc(str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function fmtBytes(b) {
        const n = Number(b) || 0;
        if (n < 1024) return `${n} B`;
        if (n < 1048576) return `${(n / 1024).toFixed(1)} KB`;
        return `${(n / 1048576).toFixed(2)} MB`;
    }

    function fmtDate(d) {
        if (!d) return '—';
        const dt = new Date(d.length === 10 ? `${d}T00:00:00` : d);
        if (Number.isNaN(dt.getTime())) return d;
        return dt.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
    }

    function toast(msg, isError = false) {
        const el = document.createElement('div');
        el.className = `toast${isError ? ' error' : ''}`;
        el.textContent = msg;
        $('toastContainer').appendChild(el);
        setTimeout(() => el.remove(), 4200);
    }

    async function api(url, opts = {}) {
        const config = { credentials: 'same-origin', ...opts };
        if (config.body && !(config.body instanceof FormData) && typeof config.body === 'object') {
            config.headers = { 'Content-Type': 'application/json', ...(config.headers || {}) };
            config.body = JSON.stringify(config.body);
        }
        let res;
        try {
            res = await fetch(url, config);
        } catch {
            throw new Error('Cannot reach the backend server. Make sure the Django server is running and open http://127.0.0.1:3000/admin');
        }
        const contentType = res.headers.get('content-type') || '';
        const data = contentType.includes('application/json') ? await res.json().catch(() => ({})) : {};
        if (!res.ok && !contentType.includes('application/json')) {
            throw new Error(`Unexpected server response (${res.status}). Open the dashboard via http://127.0.0.1:3000/admin (not Live Server or file://).`);
        }
        if (res.status === 401 && !url.includes('/api/auth/login')) {
            state.user = null;
            showLogin();
            throw new Error(data.error || 'Session expired. Please sign in again.');
        }
        if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
        return data;
    }

    // ---- Modals & Confirm ----
    function openModal(title, html, wide = false) {
        $('modalTitle').textContent = title;
        $('modalBody').innerHTML = html;
        $('modalDialog').classList.toggle('modal-wide', wide);
        $('modalBackdrop').hidden = false;
    }

    function closeModal() {
        $('modalBackdrop').hidden = true;
        $('modalBody').innerHTML = '';
        $('modalDialog').classList.remove('modal-wide');
    }

    $('modalCloseBtn').addEventListener('click', closeModal);
    $('modalBackdrop').addEventListener('click', (e) => {
        if (e.target === $('modalBackdrop')) closeModal();
    });

    function confirmDelete(title, message) {
        return new Promise((resolve) => {
            $('confirmTitle').textContent = title || 'Confirm Deletion';
            $('confirmMessage').textContent = message;
            $('confirmBackdrop').hidden = false;

            const cleanup = (result) => {
                $('confirmBackdrop').hidden = true;
                $('confirmOkBtn').onclick = null;
                $('confirmCancelBtn').onclick = null;
                resolve(result);
            };
            $('confirmOkBtn').onclick = () => cleanup(true);
            $('confirmCancelBtn').onclick = () => cleanup(false);
        });
    }

    function openPdf(title, viewUrl, downloadUrl) {
        openModal(
            title,
            `<div style="display:flex;justify-content:flex-end;gap:8px;margin-bottom:10px;">
                <a class="btn btn-secondary btn-sm" href="${esc(viewUrl)}" target="_blank" rel="noopener">Open in New Tab</a>
                <a class="btn btn-primary btn-sm" href="${esc(downloadUrl)}">Download PDF</a>
            </div>
            <iframe class="pdf-frame" src="${esc(viewUrl)}" title="${esc(title)}"></iframe>`,
            true
        );
    }

    function renderPager(containerEl, pg, onPage) {
        if (!pg || pg.totalPages <= 1) {
            containerEl.innerHTML = '';
            return;
        }
        const btns = [];
        btns.push(`<button class="btn btn-secondary btn-sm" data-p="${pg.page - 1}" ${pg.page <= 1 ? 'disabled' : ''}>Prev</button>`);
        btns.push(`<span style="font-size:13px;padding:4px 8px;color:#637186;">Page ${pg.page} of ${pg.totalPages} (${pg.total} total)</span>`);
        btns.push(`<button class="btn btn-secondary btn-sm" data-p="${pg.page + 1}" ${pg.page >= pg.totalPages ? 'disabled' : ''}>Next</button>`);
        containerEl.innerHTML = btns.join('');
        containerEl.querySelectorAll('button[data-p]').forEach((b) => {
            b.addEventListener('click', () => onPage(Number(b.dataset.p)));
        });
    }

    function catOptions(scope, selectedId = '') {
        const list = state.categories.filter((c) => c.scope === scope);
        return (
            '<option value="">— None —</option>' +
            list
                .map(
                    (c) =>
                        `<option value="${c.id}" ${String(selectedId) === String(c.id) ? 'selected' : ''}>${esc(c.name)}</option>`
                )
                .join('')
        );
    }

    async function refreshCategories() {
        try {
            const data = await api('/api/categories?includeInactive=1');
            state.categories = data.items || [];
        } catch {
            state.categories = [];
        }
    }

    // ---- Auth Views ----
    function showLogin() {
        $('loginView').hidden = false;
        $('appShell').hidden = true;
    }

    function showApp() {
        $('loginView').hidden = true;
        $('appShell').hidden = false;
        $('currentUserBadge').textContent = `${state.user.name} (${state.user.role})`;
        loadTab(state.activeTab);
    }

    $('loginForm').addEventListener('submit', async (e) => {
        e.preventDefault();
        const errEl = $('loginError');
        errEl.hidden = true;
        const btn = $('loginSubmitBtn');
        btn.disabled = true;
        btn.textContent = 'Signing in...';
        try {
            const data = await api('/api/auth/login', {
                method: 'POST',
                body: {
                    email: $('loginEmail').value.trim(),
                    password: $('loginPassword').value,
                },
            });
            state.user = data.user;
            await refreshCategories();
            showApp();
            toast(`Welcome back, ${data.user.name}!`);
        } catch (err) {
            errEl.textContent = err.message;
            errEl.hidden = false;
        } finally {
            btn.disabled = false;
            btn.textContent = 'Sign In to Dashboard';
        }
    });

    $('logoutBtn').addEventListener('click', async () => {
        await api('/api/auth/logout', { method: 'POST' }).catch(() => {});
        state.user = null;
        showLogin();
        toast('Signed out successfully.');
    });

    // Sidebar mobile drawer
    $('openSidebarBtn').addEventListener('click', () => $('sidebar').classList.add('open'));
    $('closeSidebarBtn').addEventListener('click', () => $('sidebar').classList.remove('open'));

    const TAB_TITLES = {
        overview: 'Dashboard Overview',
        people: 'People & Faculty Management',
        documents: 'PDFs & Document Library',
        assignments: 'Assignments & Academic Materials',
        news: 'News, Events & Workshops',
        committees: 'Committees & Student Activities',
        categories: 'Categories & Folders',
        settings: 'Site Content & Images',
        messages: 'Contact Messages',
        account: 'Account & Security',
    };

    $('sidebarNav').querySelectorAll('.nav-item').forEach((btn) => {
        btn.addEventListener('click', () => {
            const tab = btn.dataset.tab;
            state.activeTab = tab;
            $('sidebarNav').querySelectorAll('.nav-item').forEach((b) => b.classList.toggle('active', b === btn));
            $('sidebar').classList.remove('open');
            loadTab(tab);
        });
    });

    async function loadTab(tab) {
        $('pageHeading').textContent = TAB_TITLES[tab] || 'Dashboard';
        const content = $('contentArea');
        content.innerHTML = '<div class="loading-box">Loading...</div>';
        try {
            if (tab === 'overview') await renderOverview();
            else if (tab === 'people') await renderPeople();
            else if (tab === 'documents') await renderDocuments();
            else if (tab === 'assignments') await renderAssignments();
            else if (tab === 'news') await renderNews();
            else if (tab === 'committees') await renderCommittees();
            else if (tab === 'categories') await renderCategories();
            else if (tab === 'settings') await renderSettings();
            else if (tab === 'messages') await renderMessages();
            else if (tab === 'account') await renderAccount();
        } catch (err) {
            content.innerHTML = `<div class="alert alert-error">${esc(err.message)}</div>`;
        }
    }

    // =========================================================================
    // 1. OVERVIEW
    // =========================================================================
    async function renderOverview() {
        const data = await api('/api/search/stats');
        const c = data.counts;
        const lim = data.limits;

        $('contentArea').innerHTML = `
            <div class="stats-grid">
                <div class="stat-card"><div class="stat-label">People</div><div class="stat-value">${c.people}</div></div>
                <div class="stat-card"><div class="stat-label">PDF Documents</div><div class="stat-value">${c.documents}</div></div>
                <div class="stat-card"><div class="stat-label">Assignments</div><div class="stat-value">${c.assignments}</div></div>
                <div class="stat-card"><div class="stat-label">News &amp; Events</div><div class="stat-value">${c.news}</div></div>
                <div class="stat-card"><div class="stat-label">Committees</div><div class="stat-value">${c.committees}</div></div>
                <div class="stat-card"><div class="stat-label">Unread Messages</div><div class="stat-value">${c.unread_messages}</div></div>
                <div class="stat-card"><div class="stat-label">Total Downloads</div><div class="stat-value">${c.total_downloads}</div></div>
                <div class="stat-card"><div class="stat-label">Storage Used</div><div class="stat-value" style="font-size:22px;">${fmtBytes(c.total_storage_bytes)}</div></div>
            </div>

            <div class="panel">
                <div class="panel-header"><h3>Quick Actions</h3></div>
                <div style="display:flex;gap:10px;flex-wrap:wrap;">
                    <button class="btn btn-primary" data-quick="people">+ Add Person</button>
                    <button class="btn btn-navy" data-quick="documents">+ Upload PDF(s)</button>
                    <button class="btn btn-navy" data-quick="assignments">+ Add Assignment</button>
                    <button class="btn btn-secondary" data-quick="settings">Edit Website Content &amp; Images</button>
                </div>
                <p style="margin-top:14px;font-size:12px;color:#637186;">
                    Configured Upload Limits: PDFs/Documents up to <strong>${lim.max_pdf_size_mb} MB</strong> • Images up to <strong>${lim.max_image_size_mb} MB</strong> • Up to <strong>${lim.max_files_per_upload} files</strong> per batch upload.
                </p>
            </div>

            <div class="panel">
                <div class="panel-header"><h3>Recent Activity</h3></div>
                <div class="table-wrap">
                    ${
                        data.recent_activity.length
                            ? `<table>
                                <thead><tr><th>Action</th><th>Entity</th><th>User</th><th>When</th></tr></thead>
                                <tbody>${data.recent_activity
                                    .map(
                                        (a) => `<tr>
                                            <td><span class="badge">${esc(a.action)}</span></td>
                                            <td>${esc(a.entity_type)} ${a.entity_id ? '#' + a.entity_id : ''}</td>
                                            <td>${esc(a.user_name || 'System')}</td>
                                            <td>${esc(fmtDate(a.created_at))}</td>
                                        </tr>`
                                    )
                                    .join('')}</tbody>
                               </table>`
                            : '<div class="empty-box">No activity logged yet.</div>'
                    }
                </div>
            </div>
        `;

        $('contentArea').querySelectorAll('[data-quick]').forEach((b) => {
            b.addEventListener('click', () => {
                const tab = b.dataset.quick;
                state.activeTab = tab;
                $('sidebarNav').querySelectorAll('.nav-item').forEach((n) => n.classList.toggle('active', n.dataset.tab === tab));
                loadTab(tab);
            });
        });
    }

    // =========================================================================
    // 2. PEOPLE
    // =========================================================================
    async function renderPeople() {
        await refreshCategories();
        const params = new URLSearchParams({ page: String(state.peoplePage), limit: '15', includeUnpublished: '1' });
        if (state.peopleSearch) params.set('search', state.peopleSearch);
        if (state.peopleCat) params.set('category_id', state.peopleCat);

        const data = await api(`/api/people?${params.toString()}`);

        $('contentArea').innerHTML = `
            <div class="panel">
                <div class="panel-header">
                    <h3>People Directory (${data.pagination.total})</h3>
                    <button class="btn btn-primary" id="addPersonBtn">+ Add Person</button>
                </div>
                <div class="toolbar">
                    <input type="search" id="pSearch" placeholder="Search name, designation, email..." value="${esc(state.peopleSearch)}">
                    <select id="pCat">${catOptions('people', state.peopleCat)}</select>
                    <button class="btn btn-secondary btn-sm" id="pApplyBtn">Filter</button>
                </div>
                <div class="table-wrap">
                    ${
                        data.items.length
                            ? `<table>
                                <thead><tr><th>Photo</th><th>Name &amp; Designation</th><th>Department</th><th>Category</th><th>Status</th><th>Actions</th></tr></thead>
                                <tbody>${data.items
                                    .map(
                                        (p) => `<tr>
                                            <td><img class="thumb" src="${esc(p.photo_url || '/images/person-placeholder.svg')}" alt=""></td>
                                            <td>
                                                <strong>${esc(p.full_name)}</strong>
                                                ${p.is_featured_dean ? ' <span class="badge badge-warn">Featured Dean</span>' : ''}
                                                <div style="font-size:12px;color:#637186;">${esc(p.designation)}</div>
                                            </td>
                                            <td>${esc(p.department || '—')}</td>
                                            <td>${esc(p.category_name || '—')}</td>
                                            <td><span class="badge ${p.is_published ? 'badge-ok' : 'badge-muted'}">${p.is_published ? 'Published' : 'Hidden'}</span></td>
                                            <td>
                                                <div class="row-actions">
                                                    <button class="btn btn-secondary btn-sm" data-edit-person="${p.id}">Edit</button>
                                                    <button class="btn btn-danger btn-sm" data-del-person="${p.id}" data-name="${esc(p.full_name)}">Delete</button>
                                                </div>
                                            </td>
                                        </tr>`
                                    )
                                    .join('')}</tbody>
                               </table>`
                            : '<div class="empty-box">No people found. Click "+ Add Person" to add faculty or staff.</div>'
                    }
                </div>
                <div id="peoplePager" class="pagination"></div>
            </div>
        `;

        renderPager($('peoplePager'), data.pagination, (p) => {
            state.peoplePage = p;
            renderPeople();
        });

        $('pApplyBtn').addEventListener('click', () => {
            state.peopleSearch = $('pSearch').value.trim();
            state.peopleCat = $('pCat').value;
            state.peoplePage = 1;
            renderPeople();
        });
        $('pSearch').addEventListener('keydown', (e) => {
            if (e.key === 'Enter') $('pApplyBtn').click();
        });
        $('addPersonBtn').addEventListener('click', () => openPersonForm(null));

        const byId = new Map(data.items.map((x) => [String(x.id), x]));
        $('contentArea').querySelectorAll('[data-edit-person]').forEach((b) => {
            b.addEventListener('click', () => openPersonForm(byId.get(b.dataset.editPerson)));
        });
        $('contentArea').querySelectorAll('[data-del-person]').forEach((b) => {
            b.addEventListener('click', async () => {
                const ok = await confirmDelete('Remove Person', `Are you sure you want to permanently remove "${b.dataset.name}"?`);
                if (!ok) return;
                try {
                    const res = await api(`/api/people/${b.dataset.delPerson}`, { method: 'DELETE' });
                    toast(res.message);
                    renderPeople();
                } catch (err) {
                    toast(err.message, true);
                }
            });
        });
    }

    function openPersonForm(person) {
        const isEdit = Boolean(person);
        openModal(
            isEdit ? `Edit ${person.full_name}` : 'Add New Person',
            `
            <form id="personForm">
                <div class="form-row">
                    <div class="form-group"><label>Full Name *</label><input name="full_name" required value="${esc(person?.full_name || '')}"></div>
                    <div class="form-group"><label>Designation</label><input name="designation" value="${esc(person?.designation || '')}" placeholder="e.g. Professor, HOD"></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Department</label><input name="department" value="${esc(person?.department || '')}" placeholder="e.g. Computer Science"></div>
                    <div class="form-group"><label>Category / Group</label><select name="category_id">${catOptions('people', person?.category_id)}</select></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Email</label><input type="email" name="email" value="${esc(person?.email || '')}"></div>
                    <div class="form-group"><label>Phone</label><input name="phone" value="${esc(person?.phone || '')}"></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Office Location</label><input name="office_location" value="${esc(person?.office_location || '')}"></div>
                    <div class="form-group"><label>Display Order</label><input type="number" name="display_order" value="${esc(person?.display_order ?? 0)}"></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Qualifications</label><input name="qualifications" value="${esc(person?.qualifications || '')}" placeholder="Ph.D., M.Tech."></div>
                    <div class="form-group"><label>Specialization</label><input name="specialization" value="${esc(person?.specialization || '')}"></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Website URL</label><input type="url" name="website_url" value="${esc(person?.website_url || '')}" placeholder="https://..."></div>
                    <div class="form-group"><label>LinkedIn URL</label><input type="url" name="linkedin_url" value="${esc(person?.linkedin_url || '')}" placeholder="https://linkedin.com/in/..."></div>
                </div>
                <div class="form-group"><label>Bio / Description</label><textarea name="bio" rows="3">${esc(person?.bio || '')}</textarea></div>
                <div class="form-group"><label>Dean / Leadership Message (optional)</label><textarea name="message" rows="3">${esc(person?.message || '')}</textarea></div>
                <div class="form-group">
                    <label>Profile Picture (JPG, PNG, WebP, GIF, SVG)</label>
                    <input type="file" name="photo" accept=".jpg,.jpeg,.png,.webp,.gif,.svg">
                    ${person?.photo_url ? `<small>Current photo attached. Upload a new one to replace it.</small>` : ''}
                </div>
                <div class="checkbox-row">
                    <label><input type="checkbox" name="is_published" ${!isEdit || person.is_published ? 'checked' : ''}> Published on website</label>
                    <label><input type="checkbox" name="is_featured_dean" ${person?.is_featured_dean ? 'checked' : ''}> Feature as Dean / HOD Message</label>
                    ${person?.photo_url ? '<label><input type="checkbox" name="remove_photo"> Remove current photo</label>' : ''}
                </div>
                <div id="personFormErr" class="alert alert-error" hidden></div>
                <div style="display:flex;justify-content:flex-end;gap:10px;">
                    <button type="button" class="btn btn-secondary" id="cancelPersonBtn">Cancel</button>
                    <button type="submit" class="btn btn-primary" id="savePersonBtn">${isEdit ? 'Save Changes' : 'Add Person'}</button>
                </div>
            </form>
            `
        );

        $('cancelPersonBtn').addEventListener('click', closeModal);
        $('personForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            const fd = new FormData(e.target);
            fd.set('is_published', e.target.is_published.checked ? '1' : '0');
            fd.set('is_featured_dean', e.target.is_featured_dean.checked ? '1' : '0');
            if (e.target.remove_photo && e.target.remove_photo.checked) fd.set('remove_photo', '1');

            const btn = $('savePersonBtn');
            btn.disabled = true;
            btn.textContent = 'Saving...';
            $('personFormErr').hidden = true;
            try {
                const res = await api(isEdit ? `/api/people/${person.id}` : '/api/people', {
                    method: isEdit ? 'PUT' : 'POST',
                    body: fd,
                });
                toast(res.message);
                closeModal();
                renderPeople();
            } catch (err) {
                $('personFormErr').textContent = err.message;
                $('personFormErr').hidden = false;
            } finally {
                btn.disabled = false;
                btn.textContent = isEdit ? 'Save Changes' : 'Add Person';
            }
        });
    }

    // =========================================================================
    // 3. DOCUMENTS & PDFs
    // =========================================================================
    async function renderDocuments() {
        await refreshCategories();
        const params = new URLSearchParams({ page: String(state.docsPage), limit: '15', includeUnpublished: '1' });
        if (state.docsSearch) params.set('search', state.docsSearch);
        if (state.docsCat) params.set('category_id', state.docsCat);

        const data = await api(`/api/documents?${params.toString()}`);

        $('contentArea').innerHTML = `
            <div class="panel">
                <div class="panel-header">
                    <h3>Documents &amp; PDFs (${data.pagination.total})</h3>
                    <button class="btn btn-primary" id="uploadPdfBtn">+ Upload PDF(s)</button>
                </div>
                <div class="toolbar">
                    <input type="search" id="dSearch" placeholder="Search title, tag, folder, filename..." value="${esc(state.docsSearch)}">
                    <select id="dCat">${catOptions('document', state.docsCat)}</select>
                    <button class="btn btn-secondary btn-sm" id="dApplyBtn">Filter</button>
                </div>
                <div class="table-wrap">
                    ${
                        data.items.length
                            ? `<table>
                                <thead><tr><th>Title</th><th>Category / Folder</th><th>Version</th><th>Size</th><th>Downloads</th><th>Actions</th></tr></thead>
                                <tbody>${data.items
                                    .map(
                                        (d) => `<tr>
                                            <td>
                                                <strong>${esc(d.title)}</strong>
                                                ${!d.is_published ? ' <span class="badge badge-muted">Hidden</span>' : ''}
                                                <div style="font-size:12px;color:#637186;">${esc(d.file?.original_name || '')}</div>
                                            </td>
                                            <td>
                                                ${esc(d.category_name || '—')}
                                                ${d.folder_path ? `<div style="font-size:12px;color:#637186;">📁 ${esc(d.folder_path)}</div>` : ''}
                                            </td>
                                            <td><span class="badge badge-warn">v${esc(d.version)}</span></td>
                                            <td>${fmtBytes(d.file?.size_bytes)}</td>
                                            <td>${d.download_count}</td>
                                            <td>
                                                <div class="row-actions">
                                                    <button class="btn btn-navy btn-sm" data-view-doc="${d.id}">View</button>
                                                    <a class="btn btn-secondary btn-sm" href="${esc(d.download_url)}">Download</a>
                                                    <button class="btn btn-secondary btn-sm" data-edit-doc="${d.id}">Edit / Replace</button>
                                                    <button class="btn btn-danger btn-sm" data-del-doc="${d.id}" data-name="${esc(d.title)}">Delete</button>
                                                </div>
                                            </td>
                                        </tr>`
                                    )
                                    .join('')}</tbody>
                               </table>`
                            : '<div class="empty-box">No PDFs uploaded yet. Click "+ Upload PDF(s)" to upload single or multiple PDF files.</div>'
                    }
                </div>
                <div id="docsPager" class="pagination"></div>
            </div>
        `;

        renderPager($('docsPager'), data.pagination, (p) => {
            state.docsPage = p;
            renderDocuments();
        });

        $('dApplyBtn').addEventListener('click', () => {
            state.docsSearch = $('dSearch').value.trim();
            state.docsCat = $('dCat').value;
            state.docsPage = 1;
            renderDocuments();
        });
        $('dSearch').addEventListener('keydown', (e) => {
            if (e.key === 'Enter') $('dApplyBtn').click();
        });
        $('uploadPdfBtn').addEventListener('click', openUploadDocForm);

        const byId = new Map(data.items.map((x) => [String(x.id), x]));
        $('contentArea').querySelectorAll('[data-view-doc]').forEach((b) => {
            b.addEventListener('click', () => {
                const d = byId.get(b.dataset.viewDoc);
                if (d) openPdf(d.title, d.view_url, d.download_url);
            });
        });
        $('contentArea').querySelectorAll('[data-edit-doc]').forEach((b) => {
            b.addEventListener('click', () => openEditDocForm(b.dataset.editDoc));
        });
        $('contentArea').querySelectorAll('[data-del-doc]').forEach((b) => {
            b.addEventListener('click', async () => {
                const ok = await confirmDelete('Delete PDF', `Permanently delete "${b.dataset.name}" and its version history?`);
                if (!ok) return;
                try {
                    const res = await api(`/api/documents/${b.dataset.delDoc}`, { method: 'DELETE' });
                    toast(res.message);
                    renderDocuments();
                } catch (err) {
                    toast(err.message, true);
                }
            });
        });
    }

    function openUploadDocForm() {
        openModal(
            'Upload PDF Document(s)',
            `
            <form id="uploadDocForm">
                <div class="form-group">
                    <label>Select PDF File(s) * (multiple allowed)</label>
                    <input type="file" name="files" accept=".pdf,application/pdf" multiple required>
                    <small>Supports PDF versions 1.0–2.0. Invalid or corrupted files are automatically rejected.</small>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Title (optional for batch uploads)</label><input name="title" placeholder="Uses filename if blank"></div>
                    <div class="form-group"><label>Category</label><select name="category_id">${catOptions('document')}</select></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Folder Path</label><input name="folder_path" placeholder="e.g. BTech/2026/Notices"></div>
                    <div class="form-group"><label>Version</label><input name="version" value="1.0"></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Academic Year</label><input name="academic_year" placeholder="2026-27"></div>
                    <div class="form-group"><label>Tags (comma separated)</label><input name="tags" placeholder="syllabus, btech, cse"></div>
                </div>
                <div class="form-group"><label>Description</label><textarea name="description" rows="2"></textarea></div>
                <div class="checkbox-row"><label><input type="checkbox" name="is_published" checked> Publish immediately</label></div>
                <div id="docErr" class="alert alert-error" hidden></div>
                <div style="display:flex;justify-content:flex-end;gap:10px;">
                    <button type="button" class="btn btn-secondary" id="cancelDocBtn">Cancel</button>
                    <button type="submit" class="btn btn-primary" id="saveDocBtn">Upload PDF(s)</button>
                </div>
            </form>
            `
        );
        $('cancelDocBtn').addEventListener('click', closeModal);
        $('uploadDocForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            const fd = new FormData(e.target);
            fd.set('is_published', e.target.is_published.checked ? '1' : '0');
            const btn = $('saveDocBtn');
            btn.disabled = true;
            btn.textContent = 'Uploading...';
            $('docErr').hidden = true;
            try {
                const res = await api('/api/documents', { method: 'POST', body: fd });
                toast(res.message);
                closeModal();
                renderDocuments();
            } catch (err) {
                $('docErr').textContent = err.message;
                $('docErr').hidden = false;
            } finally {
                btn.disabled = false;
                btn.textContent = 'Upload PDF(s)';
            }
        });
    }

    async function openEditDocForm(id) {
        const data = await api(`/api/documents/${id}`);
        const d = data.item;
        const versionsHtml = (d.versions || [])
            .map(
                (v) => `<div style="display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px solid #eef2f7;font-size:13px;">
                    <span><strong>v${esc(v.version_label)}</strong> — ${esc(v.original_name)} (${fmtBytes(v.size_bytes)}) <em style="color:#637186;">${esc(v.change_note)}</em></span>
                    <a href="${esc(v.download_url)}" style="color:#174a78;font-weight:bold;">Download</a>
                </div>`
            )
            .join('');

        openModal(
            `Edit / Replace: ${d.title}`,
            `
            <form id="editDocForm">
                <div class="form-row">
                    <div class="form-group"><label>Title *</label><input name="title" required value="${esc(d.title)}"></div>
                    <div class="form-group"><label>Category</label><select name="category_id">${catOptions('document', d.category_id)}</select></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Folder Path</label><input name="folder_path" value="${esc(d.folder_path)}"></div>
                    <div class="form-group"><label>Version Label</label><input name="version" value="${esc(d.version)}"></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Academic Year</label><input name="academic_year" value="${esc(d.academic_year)}"></div>
                    <div class="form-group"><label>Tags</label><input name="tags" value="${esc(d.tags)}"></div>
                </div>
                <div class="form-group"><label>Description</label><textarea name="description" rows="2">${esc(d.description)}</textarea></div>
                <div class="form-group">
                    <label>Replace PDF File (optional — keeps previous version in history)</label>
                    <input type="file" name="file" accept=".pdf,application/pdf">
                    <input name="change_note" placeholder="Version change note (optional)" style="margin-top:6px;">
                </div>
                <div class="checkbox-row"><label><input type="checkbox" name="is_published" ${d.is_published ? 'checked' : ''}> Published on website</label></div>
                <div id="editDocErr" class="alert alert-error" hidden></div>
                <div style="display:flex;justify-content:flex-end;gap:10px;margin-bottom:16px;">
                    <button type="button" class="btn btn-secondary" id="cancelEditDocBtn">Cancel</button>
                    <button type="submit" class="btn btn-primary" id="saveEditDocBtn">Save Update</button>
                </div>
            </form>
            <div style="border-top:1px solid #dce3eb;padding-top:12px;">
                <strong style="font-size:13px;color:#102b4e;">Version History</strong>
                ${versionsHtml || '<p style="font-size:12px;color:#637186;">No version history.</p>'}
            </div>
            `
        );
        $('cancelEditDocBtn').addEventListener('click', closeModal);
        $('editDocForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            const fd = new FormData(e.target);
            fd.set('is_published', e.target.is_published.checked ? '1' : '0');
            const btn = $('saveEditDocBtn');
            btn.disabled = true;
            btn.textContent = 'Saving...';
            $('editDocErr').hidden = true;
            try {
                const res = await api(`/api/documents/${d.id}`, { method: 'PUT', body: fd });
                toast(res.message);
                closeModal();
                renderDocuments();
            } catch (err) {
                $('editDocErr').textContent = err.message;
                $('editDocErr').hidden = false;
            } finally {
                btn.disabled = false;
                btn.textContent = 'Save Update';
            }
        });
    }

    // =========================================================================
    // 4. ASSIGNMENTS & ACADEMIC MATERIALS
    // =========================================================================
    async function renderAssignments() {
        await refreshCategories();
        const params = new URLSearchParams({ page: String(state.assignPage), limit: '15', includeUnpublished: '1' });
        if (state.assignSearch) params.set('search', state.assignSearch);
        if (state.assignType) params.set('material_type', state.assignType);

        const data = await api(`/api/assignments?${params.toString()}`);

        $('contentArea').innerHTML = `
            <div class="panel">
                <div class="panel-header">
                    <h3>Assignments &amp; Academic Materials (${data.pagination.total})</h3>
                    <button class="btn btn-primary" id="addAssignBtn">+ Add Material</button>
                </div>
                <div class="toolbar">
                    <input type="search" id="aSearch" placeholder="Search title, subject, semester..." value="${esc(state.assignSearch)}">
                    <select id="aType">
                        <option value="">All Types</option>
                        <option value="assignment" ${state.assignType === 'assignment' ? 'selected' : ''}>Assignment</option>
                        <option value="notes" ${state.assignType === 'notes' ? 'selected' : ''}>Lecture Notes</option>
                        <option value="syllabus" ${state.assignType === 'syllabus' ? 'selected' : ''}>Syllabus</option>
                        <option value="lab_manual" ${state.assignType === 'lab_manual' ? 'selected' : ''}>Lab Manual</option>
                        <option value="question_paper" ${state.assignType === 'question_paper' ? 'selected' : ''}>Question Paper</option>
                        <option value="other" ${state.assignType === 'other' ? 'selected' : ''}>Other</option>
                    </select>
                    <button class="btn btn-secondary btn-sm" id="aApplyBtn">Filter</button>
                </div>
                <div class="table-wrap">
                    ${
                        data.items.length
                            ? `<table>
                                <thead><tr><th>Title</th><th>Subject / Sem</th><th>Type</th><th>Deadline</th><th>Files</th><th>Actions</th></tr></thead>
                                <tbody>${data.items
                                    .map(
                                        (a) => `<tr>
                                            <td><strong>${esc(a.title)}</strong>${!a.is_published ? ' <span class="badge badge-muted">Hidden</span>' : ''}</td>
                                            <td>${esc(a.subject || '—')}<div style="font-size:12px;color:#637186;">${esc(a.semester || '')}</div></td>
                                            <td><span class="badge">${esc(a.material_type.replace('_', ' '))}</span></td>
                                            <td>${esc(a.deadline ? fmtDate(a.deadline) : '—')}</td>
                                            <td>${(a.primary_file ? 1 : 0) + (a.attachments?.length || 0)} file(s)</td>
                                            <td>
                                                <div class="row-actions">
                                                    ${a.primary_file ? `<a class="btn btn-secondary btn-sm" href="${esc(a.primary_file.download_url)}">Download</a>` : ''}
                                                    <button class="btn btn-secondary btn-sm" data-edit-a="${a.id}">Edit</button>
                                                    <button class="btn btn-danger btn-sm" data-del-a="${a.id}" data-name="${esc(a.title)}">Delete</button>
                                                </div>
                                            </td>
                                        </tr>`
                                    )
                                    .join('')}</tbody>
                               </table>`
                            : '<div class="empty-box">No assignments or materials added yet.</div>'
                    }
                </div>
                <div id="assignPager" class="pagination"></div>
            </div>
        `;

        renderPager($('assignPager'), data.pagination, (p) => {
            state.assignPage = p;
            renderAssignments();
        });
        $('aApplyBtn').addEventListener('click', () => {
            state.assignSearch = $('aSearch').value.trim();
            state.assignType = $('aType').value;
            state.assignPage = 1;
            renderAssignments();
        });
        $('addAssignBtn').addEventListener('click', () => openAssignmentForm(null));

        const byId = new Map(data.items.map((x) => [String(x.id), x]));
        $('contentArea').querySelectorAll('[data-edit-a]').forEach((b) => {
            b.addEventListener('click', () => openAssignmentForm(byId.get(b.dataset.editA)));
        });
        $('contentArea').querySelectorAll('[data-del-a]').forEach((b) => {
            b.addEventListener('click', async () => {
                const ok = await confirmDelete('Delete Assignment', `Delete "${b.dataset.name}" and all its uploaded files?`);
                if (!ok) return;
                try {
                    const res = await api(`/api/assignments/${b.dataset.delA}`, { method: 'DELETE' });
                    toast(res.message);
                    renderAssignments();
                } catch (err) {
                    toast(err.message, true);
                }
            });
        });
    }

    function openAssignmentForm(a) {
        const isEdit = Boolean(a);
        const existingAtts =
            a?.attachments && a.attachments.length
                ? a.attachments
                      .map(
                          (att) => `<div style="display:flex;justify-content:space-between;align-items:center;padding:5px 0;font-size:13px;border-bottom:1px solid #eef2f7;">
                            <a href="${esc(att.download_url)}" style="color:#174a78;">${esc(att.label)} (${fmtBytes(att.size_bytes)})</a>
                            <button type="button" class="btn btn-danger btn-sm" data-rm-att="${att.id}">Remove</button>
                          </div>`
                      )
                      .join('')
                : '';

        openModal(
            isEdit ? `Edit: ${a.title}` : 'Add Assignment / Academic Material',
            `
            <form id="assignForm">
                <div class="form-row">
                    <div class="form-group"><label>Title *</label><input name="title" required value="${esc(a?.title || '')}"></div>
                    <div class="form-group">
                        <label>Material Type</label>
                        <select name="material_type">
                            ${['assignment', 'notes', 'syllabus', 'lab_manual', 'question_paper', 'other']
                                .map((t) => `<option value="${t}" ${a?.material_type === t ? 'selected' : ''}>${t.replace('_', ' ')}</option>`)
                                .join('')}
                        </select>
                    </div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Subject</label><input name="subject" value="${esc(a?.subject || '')}" placeholder="e.g. Data Structures"></div>
                    <div class="form-group"><label>Course Code</label><input name="course_code" value="${esc(a?.course_code || '')}" placeholder="e.g. CS-201"></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Semester</label><input name="semester" value="${esc(a?.semester || '')}" placeholder="e.g. Semester 3"></div>
                    <div class="form-group"><label>Category</label><select name="category_id">${catOptions('assignment', a?.category_id)}</select></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Deadline (YYYY-MM-DD)</label><input type="date" name="deadline" value="${esc(a?.deadline || '')}"></div>
                    <div class="form-group"><label>Max Marks</label><input name="max_marks" value="${esc(a?.max_marks || '')}" placeholder="e.g. 20"></div>
                </div>
                <div class="form-group"><label>Description</label><textarea name="description" rows="2">${esc(a?.description || '')}</textarea></div>
                <div class="form-group"><label>Instructions</label><textarea name="instructions" rows="2">${esc(a?.instructions || '')}</textarea></div>
                <div class="form-group">
                    <label>Primary PDF / Document</label>
                    <input type="file" name="primary_file" accept=".pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.txt,.zip">
                    ${a?.primary_file ? `<small>Current: ${esc(a.primary_file.original_name)} (${fmtBytes(a.primary_file.size_bytes)})</small>` : ''}
                </div>
                <div class="form-group">
                    <label>Supporting Attachments (multiple allowed)</label>
                    <input type="file" name="attachments" multiple accept=".pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.txt,.zip">
                </div>
                ${existingAtts ? `<div class="form-group"><label>Existing Supporting Files</label>${existingAtts}</div>` : ''}
                <div class="checkbox-row">
                    <label><input type="checkbox" name="is_published" ${!isEdit || a.is_published ? 'checked' : ''}> Published on website</label>
                    ${a?.primary_file ? '<label><input type="checkbox" name="remove_primary_file"> Remove primary file</label>' : ''}
                </div>
                <div id="assignErr" class="alert alert-error" hidden></div>
                <div style="display:flex;justify-content:flex-end;gap:10px;">
                    <button type="button" class="btn btn-secondary" id="cancelAssignBtn">Cancel</button>
                    <button type="submit" class="btn btn-primary" id="saveAssignBtn">${isEdit ? 'Save Changes' : 'Create Material'}</button>
                </div>
            </form>
            `
        );

        $('cancelAssignBtn').addEventListener('click', closeModal);
        $('modalBody').querySelectorAll('[data-rm-att]').forEach((btn) => {
            btn.addEventListener('click', async () => {
                try {
                    await api(`/api/assignments/${a.id}/attachments/${btn.dataset.rmAtt}`, { method: 'DELETE' });
                    btn.parentElement.remove();
                    toast('Attachment removed.');
                } catch (err) {
                    toast(err.message, true);
                }
            });
        });

        $('assignForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            const fd = new FormData(e.target);
            fd.set('is_published', e.target.is_published.checked ? '1' : '0');
            if (e.target.remove_primary_file?.checked) fd.set('remove_primary_file', '1');
            const btn = $('saveAssignBtn');
            btn.disabled = true;
            btn.textContent = 'Saving...';
            $('assignErr').hidden = true;
            try {
                const res = await api(isEdit ? `/api/assignments/${a.id}` : '/api/assignments', {
                    method: isEdit ? 'PUT' : 'POST',
                    body: fd,
                });
                toast(res.message);
                closeModal();
                renderAssignments();
            } catch (err) {
                $('assignErr').textContent = err.message;
                $('assignErr').hidden = false;
            } finally {
                btn.disabled = false;
                btn.textContent = isEdit ? 'Save Changes' : 'Create Material';
            }
        });
    }

    // =========================================================================
    // 5. NEWS & EVENTS
    // =========================================================================
    async function renderNews() {
        await refreshCategories();
        const data = await api(`/api/news?page=${state.newsPage}&limit=15&includeUnpublished=1&search=${encodeURIComponent(state.newsSearch)}`);
        $('contentArea').innerHTML = `
            <div class="panel">
                <div class="panel-header">
                    <h3>News &amp; Events (${data.pagination.total})</h3>
                    <button class="btn btn-primary" id="addNewsBtn">+ Add News / Event</button>
                </div>
                <div class="table-wrap">
                    ${
                        data.items.length
                            ? `<table>
                                <thead><tr><th>Title</th><th>Type</th><th>Date</th><th>Location</th><th>Status</th><th>Actions</th></tr></thead>
                                <tbody>${data.items
                                    .map(
                                        (n) => `<tr>
                                            <td><strong>${esc(n.title)}</strong></td>
                                            <td><span class="badge">${esc(n.event_type)}</span></td>
                                            <td>${fmtDate(n.event_date || n.created_at)}</td>
                                            <td>${esc(n.location || '—')}</td>
                                            <td><span class="badge ${n.is_published ? 'badge-ok' : 'badge-muted'}">${n.is_published ? 'Published' : 'Hidden'}</span></td>
                                            <td>
                                                <div class="row-actions">
                                                    <button class="btn btn-secondary btn-sm" data-edit-n="${n.id}">Edit</button>
                                                    <button class="btn btn-danger btn-sm" data-del-n="${n.id}" data-name="${esc(n.title)}">Delete</button>
                                                </div>
                                            </td>
                                        </tr>`
                                    )
                                    .join('')}</tbody>
                               </table>`
                            : '<div class="empty-box">No news or events posted yet.</div>'
                    }
                </div>
                <div id="newsPager" class="pagination"></div>
            </div>
        `;
        renderPager($('newsPager'), data.pagination, (p) => {
            state.newsPage = p;
            renderNews();
        });
        $('addNewsBtn').addEventListener('click', () => openNewsForm(null));
        const byId = new Map(data.items.map((x) => [String(x.id), x]));
        $('contentArea').querySelectorAll('[data-edit-n]').forEach((b) => b.addEventListener('click', () => openNewsForm(byId.get(b.dataset.editN))));
        $('contentArea').querySelectorAll('[data-del-n]').forEach((b) =>
            b.addEventListener('click', async () => {
                if (!(await confirmDelete('Delete News Item', `Delete "${b.dataset.name}"?`))) return;
                const res = await api(`/api/news/${b.dataset.delN}`, { method: 'DELETE' });
                toast(res.message);
                renderNews();
            })
        );
    }

    function openNewsForm(item) {
        const isEdit = Boolean(item);
        openModal(
            isEdit ? `Edit: ${item.title}` : 'Add News / Event',
            `<form id="newsForm">
                <div class="form-row">
                    <div class="form-group"><label>Title *</label><input name="title" required value="${esc(item?.title || '')}"></div>
                    <div class="form-group"><label>Type</label><select name="event_type">${['announcement', 'news', 'event', 'workshop'].map((t) => `<option value="${t}" ${item?.event_type === t ? 'selected' : ''}>${t}</option>`).join('')}</select></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Event Date</label><input type="date" name="event_date" value="${esc(item?.event_date || '')}"></div>
                    <div class="form-group"><label>Location</label><input name="location" value="${esc(item?.location || '')}"></div>
                </div>
                <div class="form-group"><label>Summary</label><textarea name="summary" rows="2">${esc(item?.summary || '')}</textarea></div>
                <div class="form-group"><label>Full Content</label><textarea name="content" rows="4">${esc(item?.content || '')}</textarea></div>
                <div class="form-row">
                    <div class="form-group"><label>Cover Image</label><input type="file" name="image" accept=".jpg,.jpeg,.png,.webp,.gif,.svg"></div>
                    <div class="form-group"><label>Attachment (PDF/Doc)</label><input type="file" name="attachment" accept=".pdf,.doc,.docx,.ppt,.pptx,.xlsx,.zip"></div>
                </div>
                <div class="checkbox-row">
                    <label><input type="checkbox" name="is_published" ${!isEdit || item.is_published ? 'checked' : ''}> Published</label>
                    <label><input type="checkbox" name="is_featured" ${item?.is_featured ? 'checked' : ''}> Featured</label>
                </div>
                <div id="newsErr" class="alert alert-error" hidden></div>
                <div style="display:flex;justify-content:flex-end;gap:10px;">
                    <button type="button" class="btn btn-secondary" id="cancelNewsBtn">Cancel</button>
                    <button type="submit" class="btn btn-primary" id="saveNewsBtn">${isEdit ? 'Save' : 'Publish'}</button>
                </div>
            </form>`
        );
        $('cancelNewsBtn').addEventListener('click', closeModal);
        $('newsForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            const fd = new FormData(e.target);
            fd.set('is_published', e.target.is_published.checked ? '1' : '0');
            fd.set('is_featured', e.target.is_featured.checked ? '1' : '0');
            try {
                const res = await api(isEdit ? `/api/news/${item.id}` : '/api/news', { method: isEdit ? 'PUT' : 'POST', body: fd });
                toast(res.message);
                closeModal();
                renderNews();
            } catch (err) {
                $('newsErr').textContent = err.message;
                $('newsErr').hidden = false;
            }
        });
    }

    // =========================================================================
    // 6. COMMITTEES
    // =========================================================================
    async function renderCommittees() {
        await refreshCategories();
        const data = await api('/api/committees?limit=50&includeUnpublished=1');
        $('contentArea').innerHTML = `
            <div class="panel">
                <div class="panel-header">
                    <h3>Committees (${data.items.length})</h3>
                    <button class="btn btn-primary" id="addCommBtn">+ Add Committee</button>
                </div>
                <div class="table-wrap">
                    ${
                        data.items.length
                            ? `<table>
                                <thead><tr><th>Name</th><th>Chairperson</th><th>Schedule</th><th>Status</th><th>Actions</th></tr></thead>
                                <tbody>${data.items
                                    .map(
                                        (c) => `<tr>
                                            <td><strong>${esc(c.name)}</strong></td>
                                            <td>${esc(c.chairperson_name || '—')}</td>
                                            <td>${esc(c.meeting_schedule || '—')}</td>
                                            <td><span class="badge ${c.is_published ? 'badge-ok' : 'badge-muted'}">${c.is_published ? 'Published' : 'Hidden'}</span></td>
                                            <td><div class="row-actions">
                                                <button class="btn btn-secondary btn-sm" data-edit-c="${c.id}">Edit</button>
                                                <button class="btn btn-danger btn-sm" data-del-c="${c.id}" data-name="${esc(c.name)}">Delete</button>
                                            </div></td>
                                        </tr>`
                                    )
                                    .join('')}</tbody>
                               </table>`
                            : '<div class="empty-box">No committees added yet.</div>'
                    }
                </div>
            </div>
        `;
        $('addCommBtn').addEventListener('click', () => openCommitteeForm(null));
        const byId = new Map(data.items.map((x) => [String(x.id), x]));
        $('contentArea').querySelectorAll('[data-edit-c]').forEach((b) => b.addEventListener('click', () => openCommitteeForm(byId.get(b.dataset.editC))));
        $('contentArea').querySelectorAll('[data-del-c]').forEach((b) =>
            b.addEventListener('click', async () => {
                if (!(await confirmDelete('Delete Committee', `Delete "${b.dataset.name}"?`))) return;
                const res = await api(`/api/committees/${b.dataset.delC}`, { method: 'DELETE' });
                toast(res.message);
                renderCommittees();
            })
        );
    }

    function openCommitteeForm(c) {
        const isEdit = Boolean(c);
        openModal(
            isEdit ? `Edit: ${c.name}` : 'Add Committee',
            `<form id="commForm">
                <div class="form-row">
                    <div class="form-group"><label>Committee Name *</label><input name="name" required value="${esc(c?.name || '')}"></div>
                    <div class="form-group"><label>Category</label><select name="category_id">${catOptions('committee', c?.category_id)}</select></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Chairperson</label><input name="chairperson_name" value="${esc(c?.chairperson_name || '')}"></div>
                    <div class="form-group"><label>Contact Email</label><input type="email" name="contact_email" value="${esc(c?.contact_email || '')}"></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Meeting Schedule</label><input name="meeting_schedule" value="${esc(c?.meeting_schedule || '')}"></div>
                    <div class="form-group"><label>Display Order</label><input type="number" name="display_order" value="${esc(c?.display_order ?? 0)}"></div>
                </div>
                <div class="form-group"><label>Description</label><textarea name="description" rows="2">${esc(c?.description || '')}</textarea></div>
                <div class="form-group"><label>Members (one per line)</label><textarea name="members_text" rows="3">${esc(c?.members_text || '')}</textarea></div>
                <div class="form-group"><label>Charter / Notice Document</label><input type="file" name="document" accept=".pdf,.doc,.docx"></div>
                <div class="checkbox-row"><label><input type="checkbox" name="is_published" ${!isEdit || c.is_published ? 'checked' : ''}> Published</label></div>
                <div id="commErr" class="alert alert-error" hidden></div>
                <div style="display:flex;justify-content:flex-end;gap:10px;">
                    <button type="button" class="btn btn-secondary" id="cancelCommBtn">Cancel</button>
                    <button type="submit" class="btn btn-primary">${isEdit ? 'Save' : 'Create Committee'}</button>
                </div>
            </form>`
        );
        $('cancelCommBtn').addEventListener('click', closeModal);
        $('commForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            const fd = new FormData(e.target);
            fd.set('is_published', e.target.is_published.checked ? '1' : '0');
            try {
                const res = await api(isEdit ? `/api/committees/${c.id}` : '/api/committees', { method: isEdit ? 'PUT' : 'POST', body: fd });
                toast(res.message);
                closeModal();
                renderCommittees();
            } catch (err) {
                $('commErr').textContent = err.message;
                $('commErr').hidden = false;
            }
        });
    }

    // =========================================================================
    // 7. CATEGORIES
    // =========================================================================
    async function renderCategories() {
        await refreshCategories();
        $('contentArea').innerHTML = `
            <div class="panel">
                <div class="panel-header"><h3>Add New Category</h3></div>
                <form id="catForm" class="toolbar" style="margin-bottom:0;">
                    <select name="scope" required>
                        <option value="people">People</option>
                        <option value="document">Documents / PDFs</option>
                        <option value="assignment">Assignments</option>
                        <option value="news">News &amp; Events</option>
                        <option value="committee">Committees</option>
                    </select>
                    <input name="name" required placeholder="Category name (e.g. Alumni, Circulars)" style="flex:1 1 220px;">
                    <input name="description" placeholder="Short description (optional)" style="flex:1 1 220px;">
                    <button type="submit" class="btn btn-primary">+ Add</button>
                </form>
            </div>
            <div class="panel">
                <div class="panel-header"><h3>All Categories (${state.categories.length})</h3></div>
                <div class="table-wrap">
                    <table>
                        <thead><tr><th>Scope</th><th>Name</th><th>Slug</th><th>Items</th><th>Actions</th></tr></thead>
                        <tbody>${state.categories
                            .map(
                                (c) => `<tr>
                                    <td><span class="badge">${esc(c.scope)}</span></td>
                                    <td><strong>${esc(c.name)}</strong><div style="font-size:12px;color:#637186;">${esc(c.description)}</div></td>
                                    <td><code>${esc(c.slug)}</code></td>
                                    <td>${c.item_count}</td>
                                    <td><button class="btn btn-danger btn-sm" data-del-cat="${c.id}" data-name="${esc(c.name)}">Delete</button></td>
                                </tr>`
                            )
                            .join('')}</tbody>
                    </table>
                </div>
            </div>
        `;
        $('catForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            try {
                const res = await api('/api/categories', {
                    method: 'POST',
                    body: {
                        scope: e.target.scope.value,
                        name: e.target.name.value.trim(),
                        description: e.target.description.value.trim(),
                    },
                });
                toast(res.message);
                renderCategories();
            } catch (err) {
                toast(err.message, true);
            }
        });
        $('contentArea').querySelectorAll('[data-del-cat]').forEach((b) =>
            b.addEventListener('click', async () => {
                if (!(await confirmDelete('Delete Category', `Delete category "${b.dataset.name}"? Items inside it will NOT be deleted.`))) return;
                const res = await api(`/api/categories/${b.dataset.delCat}`, { method: 'DELETE' });
                toast(res.message);
                renderCategories();
            })
        );
    }

    // =========================================================================
    // 8. SITE CONTENT & BRANDING IMAGES (Upload official Sanskaram images!)
    // =========================================================================
    async function renderSettings() {
        const data = await api('/api/settings');
        const s = data.settings || {};

        const imgCards = [
            { key: 'logo_url', label: 'University Logo', fallback: '/images/sanskaram-favicon.png' },
            { key: 'powered_by_logo_url', label: 'Powered By Logo', fallback: '/images/powered-by-placeholder.svg' },
            { key: 'about_image_url', label: 'Department / About Image', fallback: '/images/department-01.jpg' },
            { key: 'hero_bg_url', label: 'Hero Banner Background', fallback: '/images/department-placeholder.svg' },
            { key: 'dean_fallback_image_url', label: 'Default Dean Photo', fallback: '/images/person-placeholder.svg' },
        ];

        $('contentArea').innerHTML = `
            <div class="panel">
                <div class="panel-header"><h3>Website Images &amp; Branding</h3></div>
                <p style="font-size:13px;color:#637186;margin-bottom:14px;">Upload your official logos and campus photos (e.g., from sanskaramuniversity.com). Changes reflect immediately on the live website.</p>
                <div class="image-upload-grid">
                    ${imgCards
                        .map(
                            (ic) => `<div class="image-upload-card">
                                <strong style="font-size:13px;color:#102b4e;">${esc(ic.label)}</strong>
                                <img id="prev_${ic.key}" src="${esc(s[ic.key] || ic.fallback)}" alt="${esc(ic.label)}">
                                <input type="file" accept=".jpg,.jpeg,.png,.webp,.gif,.svg" data-img-key="${ic.key}">
                            </div>`
                        )
                        .join('')}
                </div>
            </div>

            <div class="panel">
                <div class="panel-header"><h3>Website Text &amp; Contact Information</h3></div>
                <form id="settingsForm">
                    <div class="form-row">
                        <div class="form-group"><label>University Name</label><input name="university_name" value="${esc(s.university_name || '')}"></div>
                        <div class="form-group"><label>School / Department Name</label><input name="school_name" value="${esc(s.school_name || '')}"></div>
                    </div>
                    <div class="form-row">
                        <div class="form-group"><label>Contact Email</label><input type="email" name="contact_email" value="${esc(s.contact_email || '')}"></div>
                        <div class="form-group"><label>Contact Phone</label><input name="contact_phone" value="${esc(s.contact_phone || '')}"></div>
                    </div>
                    <div class="form-group"><label>Campus Address</label><input name="contact_address" value="${esc(s.contact_address || '')}"></div>
                    <div class="form-row">
                        <div class="form-group"><label>Hero Heading</label><input name="hero_title" value="${esc(s.hero_title || '')}"></div>
                        <div class="form-group"><label>Powered By Label</label><input name="powered_by_label" value="${esc(s.powered_by_label || '')}"></div>
                    </div>
                    <div class="form-group"><label>Hero Subtitle</label><textarea name="hero_subtitle" rows="2">${esc(s.hero_subtitle || '')}</textarea></div>
                    <div class="form-group"><label>About Section Heading</label><input name="about_title" value="${esc(s.about_title || '')}"></div>
                    <div class="form-group"><label>About Paragraph 1</label><textarea name="about_paragraph_1" rows="2">${esc(s.about_paragraph_1 || '')}</textarea></div>
                    <div class="form-group"><label>About Paragraph 2</label><textarea name="about_paragraph_2" rows="2">${esc(s.about_paragraph_2 || '')}</textarea></div>
                    <div class="form-group"><label>Dean Section Heading</label><input name="dean_section_title" value="${esc(s.dean_section_title || '')}"></div>
                    <div class="form-row">
                        <div class="form-group"><label>Academics Card Text</label><input name="academics_card_text" value="${esc(s.academics_card_text || '')}"></div>
                        <div class="form-group"><label>News &amp; Events Card Text</label><input name="news_card_text" value="${esc(s.news_card_text || '')}"></div>
                    </div>
                    <div class="form-row">
                        <div class="form-group"><label>Committee Card Text</label><input name="committee_card_text" value="${esc(s.committee_card_text || '')}"></div>
                        <div class="form-group"><label>Footer Note</label><input name="footer_note" value="${esc(s.footer_note || '')}"></div>
                    </div>
                    <div class="form-group"><label>Accessibility Statement</label><textarea name="accessibility_note" rows="2">${esc(s.accessibility_note || '')}</textarea></div>
                    <button type="submit" class="btn btn-primary" id="saveSettingsBtn">Save Website Content</button>
                </form>
            </div>
        `;

        $('contentArea').querySelectorAll('input[data-img-key]').forEach((input) => {
            input.addEventListener('change', async () => {
                const file = input.files && input.files[0];
                if (!file) return;
                const key = input.dataset.imgKey;
                const fd = new FormData();
                fd.append('image', file);
                try {
                    const res = await api(`/api/settings/image/${key}`, { method: 'POST', body: fd });
                    $(`prev_${key}`).src = `${res.url}?t=${Date.now()}`;
                    toast(`${key.replace(/_/g, ' ')} updated!`);
                } catch (err) {
                    toast(err.message, true);
                } finally {
                    input.value = '';
                }
            });
        });

        $('settingsForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            const payload = {};
            new FormData(e.target).forEach((v, k) => (payload[k] = v));
            const btn = $('saveSettingsBtn');
            btn.disabled = true;
            btn.textContent = 'Saving...';
            try {
                const res = await api('/api/settings', { method: 'PUT', body: { settings: payload } });
                toast(res.message);
            } catch (err) {
                toast(err.message, true);
            } finally {
                btn.disabled = false;
                btn.textContent = 'Save Website Content';
            }
        });
    }

    // =========================================================================
    // 9. CONTACT MESSAGES
    // =========================================================================
    async function renderMessages() {
        const data = await api(`/api/contacts?limit=50${state.msgStatus ? '&status=' + state.msgStatus : ''}`);
        $('contentArea').innerHTML = `
            <div class="panel">
                <div class="panel-header">
                    <h3>Contact Messages (${data.pagination.total})</h3>
                    <select id="msgFilter" style="padding:7px 10px;border:1px solid #cbd5e1;border-radius:4px;">
                        <option value="">All Statuses</option>
                        <option value="new" ${state.msgStatus === 'new' ? 'selected' : ''}>New</option>
                        <option value="read" ${state.msgStatus === 'read' ? 'selected' : ''}>Read</option>
                        <option value="resolved" ${state.msgStatus === 'resolved' ? 'selected' : ''}>Resolved</option>
                    </select>
                </div>
                <div class="table-wrap">
                    ${
                        data.items.length
                            ? `<table>
                                <thead><tr><th>Sender</th><th>Subject &amp; Message</th><th>Status</th><th>Received</th><th>Actions</th></tr></thead>
                                <tbody>${data.items
                                    .map(
                                        (m) => `<tr>
                                            <td><strong>${esc(m.name)}</strong><div style="font-size:12px;color:#637186;">${esc(m.email)} ${m.phone ? '• ' + esc(m.phone) : ''}</div></td>
                                            <td><strong>${esc(m.subject || '(No subject)')}</strong><div style="font-size:13px;color:#637186;">${esc(m.message)}</div></td>
                                            <td>
                                                <select data-msg-status="${m.id}" style="padding:4px 6px;border-radius:4px;border:1px solid #cbd5e1;">
                                                    <option value="new" ${m.status === 'new' ? 'selected' : ''}>New</option>
                                                    <option value="read" ${m.status === 'read' ? 'selected' : ''}>Read</option>
                                                    <option value="resolved" ${m.status === 'resolved' ? 'selected' : ''}>Resolved</option>
                                                </select>
                                            </td>
                                            <td>${fmtDate(m.created_at)}</td>
                                            <td><button class="btn btn-danger btn-sm" data-del-msg="${m.id}">Delete</button></td>
                                        </tr>`
                                    )
                                    .join('')}</tbody>
                               </table>`
                            : '<div class="empty-box">No contact messages yet.</div>'
                    }
                </div>
            </div>
        `;
        $('msgFilter').addEventListener('change', (e) => {
            state.msgStatus = e.target.value;
            renderMessages();
        });
        $('contentArea').querySelectorAll('[data-msg-status]').forEach((sel) =>
            sel.addEventListener('change', async () => {
                await api(`/api/contacts/${sel.dataset.msgStatus}`, { method: 'PUT', body: { status: sel.value } });
                toast('Status updated.');
            })
        );
        $('contentArea').querySelectorAll('[data-del-msg]').forEach((b) =>
            b.addEventListener('click', async () => {
                if (!(await confirmDelete('Delete Message', 'Delete this inquiry permanently?'))) return;
                await api(`/api/contacts/${b.dataset.delMsg}`, { method: 'DELETE' });
                toast('Message deleted.');
                renderMessages();
            })
        );
    }

    // =========================================================================
    // 10. ACCOUNT & USERS
    // =========================================================================
    async function renderAccount() {
        let usersHtml = '';
        if (state.user.role === 'superadmin') {
            const uData = await api('/api/auth/users');
            usersHtml = `
                <div class="panel">
                    <div class="panel-header"><h3>Admin Users</h3></div>
                    <form id="newUserForm" class="toolbar">
                        <input name="name" required placeholder="Full name">
                        <input name="email" type="email" required placeholder="Email">
                        <input name="password" type="password" required minlength="8" placeholder="Password (min 8)">
                        <select name="role"><option value="editor">Editor</option><option value="admin">Admin</option><option value="superadmin">Superadmin</option></select>
                        <button type="submit" class="btn btn-primary btn-sm">+ Create User</button>
                    </form>
                    <div class="table-wrap">
                        <table>
                            <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Last Login</th><th>Action</th></tr></thead>
                            <tbody>${uData.items
                                .map(
                                    (u) => `<tr>
                                        <td><strong>${esc(u.name)}</strong></td>
                                        <td>${esc(u.email)}</td>
                                        <td><span class="badge">${esc(u.role)}</span></td>
                                        <td>${fmtDate(u.last_login_at)}</td>
                                        <td>${u.id !== state.user.id ? `<button class="btn btn-danger btn-sm" data-del-u="${u.id}" data-name="${esc(u.email)}">Delete</button>` : '<span style="font-size:12px;color:#637186;">You</span>'}</td>
                                    </tr>`
                                )
                                .join('')}</tbody>
                        </table>
                    </div>
                </div>
            `;
        }

        $('contentArea').innerHTML = `
            <div class="panel">
                <div class="panel-header"><h3>Change Password</h3></div>
                <form id="pwForm" style="max-width:440px;">
                    <div class="form-group"><label>Current Password</label><input type="password" name="currentPassword" required></div>
                    <div class="form-group"><label>New Password (min 8 characters)</label><input type="password" name="newPassword" required minlength="8"></div>
                    <button type="submit" class="btn btn-primary">Update Password</button>
                </form>
            </div>
            ${usersHtml}
        `;

        $('pwForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            try {
                const res = await api('/api/auth/change-password', {
                    method: 'POST',
                    body: {
                        currentPassword: e.target.currentPassword.value,
                        newPassword: e.target.newPassword.value,
                    },
                });
                toast(res.message);
                e.target.reset();
            } catch (err) {
                toast(err.message, true);
            }
        });

        const nu = $('newUserForm');
        if (nu) {
            nu.addEventListener('submit', async (e) => {
                e.preventDefault();
                try {
                    const res = await api('/api/auth/users', {
                        method: 'POST',
                        body: {
                            name: nu.name.value.trim(),
                            email: nu.email.value.trim(),
                            password: nu.password.value,
                            role: nu.role.value,
                        },
                    });
                    toast(res.message);
                    renderAccount();
                } catch (err) {
                    toast(err.message, true);
                }
            });
            $('contentArea').querySelectorAll('[data-del-u]').forEach((b) =>
                b.addEventListener('click', async () => {
                    if (!(await confirmDelete('Delete User', `Remove admin user "${b.dataset.name}"?`))) return;
                    await api(`/api/auth/users/${b.dataset.delU}`, { method: 'DELETE' });
                    toast('User deleted.');
                    renderAccount();
                })
            );
        }
    }

    // ---- Boot ----
    (async function init() {
        const isFile = window.location.protocol === 'file:';
        const isStaticLiveServer = ['5500', '5501', '5502'].includes(window.location.port);
        if (isFile || isStaticLiveServer) {
            showLogin();
            const errEl = $('loginError');
            errEl.innerHTML = 'You opened this page on a static preview server (no Python backend). Please open <a href="http://127.0.0.1:3000/admin" style="text-decoration:underline;font-weight:bold;">http://127.0.0.1:3000/admin</a> instead.';
            errEl.hidden = false;
            return;
        }
        try {
            const me = await api('/api/auth/me');
            state.user = me.user;
            await refreshCategories();
            showApp();
        } catch {
            showLogin();
        }
    })();
})();
