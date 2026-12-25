'use strict';

(function () {
    const state = {
        settings: {},
        featuredDean: null,
        summaryCounts: { people: 0, documents: 0, assignments: 0, news: 0, committees: 0 },
        metricsAnimated: false,
        people: { page: 1, search: '', category_id: '', department: '' },
        docs: { page: 1, search: '', category_id: '', folder: '' },
        assignments: { page: 1, search: '', material_type: '', semester: '', subject: '' },
        news: { page: 1, search: '', event_type: '' },
    };

    const MATERIAL_LABELS = {
        assignment: 'Assignment',
        notes: 'Lecture Notes',
        syllabus: 'Syllabus',
        lab_manual: 'Lab Manual',
        question_paper: 'Question Paper',
        other: 'Other',
    };

    const EVENT_LABELS = {
        announcement: 'Announcement',
        news: 'News',
        event: 'Event',
        workshop: 'Workshop',
    };

    function $(id) {
        return document.getElementById(id);
    }

    function escapeHtml(str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function formatBytes(bytes) {
        const b = Number(bytes) || 0;
        if (b < 1024) return `${b} B`;
        if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`;
        return `${(b / (1024 * 1024)).toFixed(2)} MB`;
    }

    function formatDate(dateStr) {
        if (!dateStr) return '';
        const d = new Date(dateStr.length === 10 ? `${dateStr}T00:00:00` : dateStr);
        if (Number.isNaN(d.getTime())) return dateStr;
        return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
    }

    function debounce(fn, ms = 250) {
        let timer;
        return (...args) => {
            clearTimeout(timer);
            timer = setTimeout(() => fn(...args), ms);
        };
    }

    function showToast(message, isError = false) {
        const container = $('toastContainer');
        if (!container) return;
        const el = document.createElement('div');
        el.className = `toast${isError ? ' error' : ''}`;
        el.textContent = message;
        container.appendChild(el);
        setTimeout(() => el.remove(), 4000);
    }

    async function apiGet(url) {
        const res = await fetch(url, { credentials: 'same-origin' });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
        return data;
    }

    // Display current year
    $('year').textContent = new Date().getFullYear();

    // =========================================================================
    // SCROLLYTELLING ENGINE (60fps GPU-accelerated, zero external libraries)
    // =========================================================================
    const prefersReducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const rootStyle = document.documentElement.style;

    // 1. Reveal-on-scroll observer (reusable for dynamically loaded cards!)
    let revealObserver = null;
    if ('IntersectionObserver' in window && !prefersReducedMotion) {
        revealObserver = new IntersectionObserver(
            (entries) => {
                entries.forEach((entry) => {
                    if (entry.isIntersecting) {
                        const delay = Number(entry.target.dataset.delay) || 0;
                        if (delay > 0) {
                            entry.target.style.transitionDelay = `${delay}ms`;
                        }
                        entry.target.classList.add('is-visible');
                        revealObserver.unobserve(entry.target);
                    }
                });
            },
            { threshold: 0.12, rootMargin: '0px 0px -40px 0px' }
        );
    }

    function observeReveals(scope = document) {
        const nodes = scope.querySelectorAll('.reveal:not(.is-visible)');
        nodes.forEach((el, idx) => {
            if (!el.dataset.delay && (el.classList.contains('person-card') || el.classList.contains('resource-card') || el.classList.contains('news-card') || el.classList.contains('card'))) {
                el.dataset.delay = String((idx % 6) * 70);
            }
            if (revealObserver) {
                revealObserver.observe(el);
            } else {
                el.classList.add('is-visible');
            }
        });
    }

    // 2. Sticky Split Narrative Step Highlighter (#about)
    const aboutSteps = Array.from(document.querySelectorAll('#aboutSteps .scrolly-step'));
    const aboutSlides = Array.from(document.querySelectorAll('#aboutVisualSlides .visual-slide'));
    const aboutStepBadge = $('aboutStepBadge');
    const aboutStepCaption = $('aboutStepCaption');

    function setActiveAboutStep(index) {
        aboutSteps.forEach((step, i) => {
            step.classList.toggle('is-active', i === index);
        });
        aboutSlides.forEach((img, i) => {
            img.classList.toggle('is-active', i === index);
        });
        const active = aboutSteps[index];
        if (active && aboutStepBadge && aboutStepCaption) {
            aboutStepBadge.textContent = `0${index + 1} / 0${aboutSteps.length}`;
            aboutStepCaption.textContent = active.dataset.caption || '';
            const zoom = 1 + index * 0.035;
            rootStyle.setProperty('--about-img-scale', String(zoom));
        }
    }

    if ('IntersectionObserver' in window && aboutSteps.length) {
        const stepObserver = new IntersectionObserver(
            (entries) => {
                entries.forEach((entry) => {
                    if (entry.isIntersecting) {
                        const idx = Number(entry.target.dataset.step) || 0;
                        setActiveAboutStep(idx);
                    }
                });
            },
            { rootMargin: '-36% 0px -42% 0px', threshold: 0.05 }
        );
        aboutSteps.forEach((s) => stepObserver.observe(s));
    }

    // 3. Animated Live Counters when Metrics Strip scrolls into view
    function animateCount(el, target) {
        const end = Math.max(0, Number(target) || 0);
        if (prefersReducedMotion || end === 0) {
            el.textContent = String(end);
            return;
        }
        const duration = 900;
        const start = performance.now();
        function tick(now) {
            const t = Math.min(1, (now - start) / duration);
            const eased = 1 - Math.pow(1 - t, 3);
            el.textContent = String(Math.round(end * eased));
            if (t < 1) requestAnimationFrame(tick);
        }
        requestAnimationFrame(tick);
    }

    function runMetricsAnimation() {
        if (state.metricsAnimated) return;
        state.metricsAnimated = true;
        document.querySelectorAll('#metricsStrip .metric-number').forEach((el) => {
            const key = el.dataset.countTarget;
            animateCount(el, state.summaryCounts[key] || 0);
        });
    }

    let metricsInView = false;
    if ('IntersectionObserver' in window && $('metricsStrip')) {
        const metricsObserver = new IntersectionObserver(
            (entries) => {
                if (entries.some((e) => e.isIntersecting)) {
                    metricsInView = true;
                    runMetricsAnimation();
                    metricsObserver.disconnect();
                }
            },
            { threshold: 0.25 }
        );
        metricsObserver.observe($('metricsStrip'));
    }

    // 4. Active Chapter Rail & Sticky Nav Highlighting
    const chapterDots = Array.from(document.querySelectorAll('#chapterRail .chapter-dot'));
    const navLinks = Array.from(document.querySelectorAll('#mainNav a[data-nav]'));
    const trackedSections = Array.from(document.querySelectorAll('[data-chapter]'));

    function setActiveChapter(chapterId) {
        chapterDots.forEach((dot) => {
            dot.classList.toggle('active', dot.dataset.chapterTarget === chapterId);
        });
        const navMap = {
            home: 'home',
            about: 'about',
            people: 'people',
            peopleDirectory: 'people',
            academics: 'academics',
            documents: 'academics',
            assignments: 'academics',
            'news-section': 'news-section',
            'committee-section': 'committee-section',
            'contact-section': 'contact-section',
        };
        const activeNav = navMap[chapterId] || 'home';
        navLinks.forEach((a) => {
            a.classList.toggle('active', a.dataset.nav === activeNav);
        });
    }

    // 5. Scroll-linked Parallax + Progress Rail (requestAnimationFrame throttled)
    const heroEl = $('home');
    const deanEl = $('featuredDeanCard');
    const scrollCue = $('scrollCue');
    let ticking = false;

    function updateScrollEffects() {
        ticking = false;
        const scrollY = window.scrollY || window.pageYOffset || 0;
        const docHeight = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
        const progress = Math.min(1, Math.max(0, scrollY / docHeight));
        rootStyle.setProperty('--scroll-progress', progress.toFixed(4));

        if (scrollCue) {
            scrollCue.classList.toggle('is-hidden', scrollY > 90);
        }

        if (!prefersReducedMotion) {
            // Hero parallax & gentle text fade
            if (heroEl) {
                const h = heroEl.offsetHeight || 600;
                const ratio = Math.min(1.2, Math.max(0, scrollY / h));
                rootStyle.setProperty('--hero-shift', `${(scrollY * 0.24).toFixed(1)}px`);
                rootStyle.setProperty('--hero-scale', (1 + ratio * 0.08).toFixed(3));
                rootStyle.setProperty('--hero-content-shift', `${(scrollY * 0.14).toFixed(1)}px`);
                rootStyle.setProperty('--hero-content-opacity', Math.max(0, 1 - ratio * 1.15).toFixed(3));
            }

            // Dean portrait gentle parallax shift
            if (deanEl) {
                const rect = deanEl.getBoundingClientRect();
                const viewH = window.innerHeight || 800;
                if (rect.top < viewH && rect.bottom > 0) {
                    const norm = (rect.top + rect.height / 2 - viewH / 2) / viewH;
                    rootStyle.setProperty('--dean-shift', `${(norm * 26).toFixed(1)}px`);
                }
            }
        }

        // Determine active chapter by closest section crossing upper third
        const probeY = scrollY + Math.max(160, (window.innerHeight || 800) * 0.34);
        let currentChapter = 'home';
        for (const sec of trackedSections) {
            const top = sec.getBoundingClientRect().top + scrollY;
            if (top <= probeY) {
                currentChapter = sec.dataset.chapter;
            }
        }
        setActiveChapter(currentChapter);
    }

    window.addEventListener(
        'scroll',
        () => {
            if (!ticking) {
                ticking = true;
                requestAnimationFrame(updateScrollEffects);
            }
        },
        { passive: true }
    );
    window.addEventListener('resize', () => requestAnimationFrame(updateScrollEffects), { passive: true });

    // Initial pass
    observeReveals(document);
    updateScrollEffects();

    // =========================================================================
    // MODAL HELPERS
    // =========================================================================
    const modalBackdrop = $('modalBackdrop');
    const modalDialog = $('modalDialog');
    const modalTitle = $('modalTitle');
    const modalBody = $('modalBody');

    function openModal(title, htmlContent, wide = false) {
        modalTitle.textContent = title;
        modalBody.innerHTML = htmlContent;
        modalDialog.classList.toggle('modal-wide', wide);
        modalBackdrop.hidden = false;
        document.body.style.overflow = 'hidden';
    }

    function closeModal() {
        modalBackdrop.hidden = true;
        modalBody.innerHTML = '';
        modalDialog.classList.remove('modal-wide');
        document.body.style.overflow = '';
    }

    $('modalCloseBtn').addEventListener('click', closeModal);
    modalBackdrop.addEventListener('click', (e) => {
        if (e.target === modalBackdrop) closeModal();
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && !modalBackdrop.hidden) closeModal();
    });

    function openPdfPreview(title, viewUrl, downloadUrl) {
        const safeView = escapeHtml(viewUrl);
        const safeDownload = escapeHtml(downloadUrl);
        openModal(
            title || 'Document Preview',
            `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px;">
                <span style="font-size:13px;color:#637186;">If your browser blocks inline preview, use the Download button.</span>
                <div style="display:flex;gap:8px;">
                    <a class="btn btn-sm btn-secondary" href="${safeView}" target="_blank" rel="noopener">Open in New Tab</a>
                    <a class="btn btn-sm" href="${safeDownload}">Download PDF</a>
                </div>
            </div>
            <iframe class="pdf-frame" src="${safeView}" title="${escapeHtml(title)}"></iframe>
            `,
            true
        );
    }

    function openPersonModal(person) {
        if (!person) return;
        const photo = person.photo_url || '/images/person-placeholder.svg';
        const lines = [];
        if (person.email) {
            lines.push(`<p><strong>Email:</strong> <a href="mailto:${escapeHtml(person.email)}" style="color:#174a78;font-weight:bold;">${escapeHtml(person.email)}</a></p>`);
        }
        if (person.phone) {
            lines.push(`<p><strong>Phone:</strong> <a href="tel:${escapeHtml(person.phone)}" style="color:#174a78;font-weight:bold;">${escapeHtml(person.phone)}</a></p>`);
        }
        if (person.office_location) lines.push(`<p><strong>Office:</strong> ${escapeHtml(person.office_location)}</p>`);
        if (person.qualifications) lines.push(`<p><strong>Qualifications:</strong> ${escapeHtml(person.qualifications)}</p>`);
        if (person.specialization) lines.push(`<p><strong>Specialization:</strong> ${escapeHtml(person.specialization)}</p>`);
        if (person.website_url) {
            lines.push(`<p><strong>Website:</strong> <a href="${escapeHtml(person.website_url)}" target="_blank" rel="noopener" style="color:#174a78;">Visit Profile ↗</a></p>`);
        }
        if (person.linkedin_url) {
            lines.push(`<p><strong>LinkedIn:</strong> <a href="${escapeHtml(person.linkedin_url)}" target="_blank" rel="noopener" style="color:#174a78;">View LinkedIn ↗</a></p>`);
        }

        openModal(
            person.full_name,
            `
            <div class="profile-modal-head">
                <img src="${escapeHtml(photo)}" alt="${escapeHtml(person.full_name)}">
                <div>
                    <h4 style="color:#102b4e;font-size:22px;margin-bottom:4px;">${escapeHtml(person.full_name)}</h4>
                    <p style="color:#174a78;font-weight:bold;margin-bottom:4px;">${escapeHtml(person.designation || 'Faculty Member')}</p>
                    <p style="color:#637186;margin-bottom:6px;">${escapeHtml(person.department || '')}</p>
                    ${person.category_name ? `<span class="pill pill-gold">${escapeHtml(person.category_name)}</span>` : ''}
                </div>
            </div>
            ${person.message ? `<div style="background:#f3f6fa;padding:14px;border-left:4px solid #eab548;border-radius:4px;margin-bottom:14px;"><strong style="color:#102b4e;display:block;margin-bottom:4px;">Message</strong><p style="white-space:pre-line;color:#243247;">${escapeHtml(person.message)}</p></div>` : ''}
            ${person.bio ? `<div style="margin-bottom:14px;"><strong style="color:#102b4e;display:block;margin-bottom:4px;">About</strong><p style="white-space:pre-line;color:#637186;">${escapeHtml(person.bio)}</p></div>` : ''}
            <div style="display:grid;gap:6px;font-size:14px;">${lines.join('')}</div>
            `
        );
    }

    function openNewsModal(item) {
        if (!item) return;
        const imgHtml = item.image_url
            ? `<img src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.title)}" style="width:100%;max-height:300px;object-fit:cover;border-radius:6px;margin-bottom:16px;">`
            : '';
        const attHtml = item.attachment
            ? `<div style="margin-top:16px;display:flex;gap:10px;flex-wrap:wrap;">
                ${item.attachment.mime_type === 'application/pdf' ? `<button type="button" class="btn btn-sm btn-navy" id="newsAttPreviewBtn">Preview Attachment</button>` : ''}
                <a class="btn btn-sm" href="${escapeHtml(item.attachment.download_url)}">Download ${escapeHtml(item.attachment.original_name)}</a>
               </div>`
            : '';

        openModal(
            item.title,
            `
            ${imgHtml}
            <div style="display:flex;gap:10px;flex-wrap:wrap;margin-bottom:12px;font-size:13px;color:#65758a;">
                <span class="pill pill-gold">${escapeHtml(EVENT_LABELS[item.event_type] || item.event_type)}</span>
                ${item.event_date ? `<span>📅 ${escapeHtml(formatDate(item.event_date))}</span>` : ''}
                ${item.location ? `<span>📍 ${escapeHtml(item.location)}</span>` : ''}
            </div>
            ${item.summary ? `<p style="font-weight:bold;color:#102b4e;margin-bottom:10px;">${escapeHtml(item.summary)}</p>` : ''}
            <p style="white-space:pre-line;color:#243247;">${escapeHtml(item.content || item.summary || '')}</p>
            ${attHtml}
            `
        );
        const btn = $('newsAttPreviewBtn');
        if (btn && item.attachment) {
            btn.addEventListener('click', () =>
                openPdfPreview(item.title, item.attachment.view_url, item.attachment.download_url)
            );
        }
    }

    function renderPagination(container, pagination, onPage) {
        if (!pagination || pagination.totalPages <= 1) {
            container.innerHTML = '';
            return;
        }
        const { page, totalPages } = pagination;
        const buttons = [];
        buttons.push(`<button type="button" class="page-btn" data-page="${page - 1}" ${page <= 1 ? 'disabled' : ''}>← Prev</button>`);
        const start = Math.max(1, page - 2);
        const end = Math.min(totalPages, page + 2);
        for (let i = start; i <= end; i++) {
            buttons.push(`<button type="button" class="page-btn${i === page ? ' active' : ''}" data-page="${i}">${i}</button>`);
        }
        buttons.push(`<button type="button" class="page-btn" data-page="${page + 1}" ${page >= totalPages ? 'disabled' : ''}>Next →</button>`);
        container.innerHTML = buttons.join('');
        container.querySelectorAll('button[data-page]').forEach((btn) => {
            btn.addEventListener('click', () => {
                const target = Number(btn.dataset.page);
                if (target >= 1 && target <= totalPages && target !== page) onPage(target);
            });
        });
    }

    function setLoading(statusEl, listEl, text = 'Loading...') {
        if (statusEl) statusEl.innerHTML = `<div class="loading-state"><span class="spinner"></span>${escapeHtml(text)}</div>`;
        if (listEl) listEl.innerHTML = '';
    }

    function clearStatus(statusEl) {
        if (statusEl) statusEl.innerHTML = '';
    }

    // =========================================================================
    // API DATA LOADERS
    // =========================================================================
    async function loadSettings() {
        try {
            const data = await apiGet('/api/settings');
            const s = data.settings || {};
            state.settings = s;

            if (s.university_name) {
                $('siteUniversityName').textContent = s.university_name;
                $('footerUniversityName').textContent = s.university_name;
                document.title = `${s.university_name}${s.school_name ? ' | ' + s.school_name : ''}`;
            }
            if (s.school_name) {
                $('siteSchoolName').textContent = s.school_name;
                $('footerSchoolName').textContent = s.school_name;
            }
            if (s.powered_by_label) $('poweredByLabel').textContent = s.powered_by_label;
            if (s.logo_url) $('siteLogoImg').src = s.logo_url;
            if (s.powered_by_logo_url) $('poweredByImg').src = s.powered_by_logo_url;
            if (s.about_image_url) $('aboutImage').src = s.about_image_url;
            if (s.hero_bg_url && $('heroBgLayer')) {
                $('heroBgLayer').style.backgroundImage = `url("${s.hero_bg_url}")`;
            }
            if (s.hero_title) $('heroTitle').textContent = s.hero_title;
            if (s.hero_subtitle) {
                $('heroSubtitle').innerHTML = escapeHtml(s.hero_subtitle).replace(/\n/g, '<br>');
            }
            if (s.about_title) $('aboutTitle').textContent = s.about_title;
            if (s.about_paragraph_1) $('aboutParagraph1').textContent = s.about_paragraph_1;
            if (s.about_paragraph_2) $('aboutParagraph2').textContent = s.about_paragraph_2;
            if (s.dean_section_title) $('deanSectionTitle').textContent = s.dean_section_title;
            if (s.academics_card_text) $('academicsCardText').textContent = s.academics_card_text;
            if (s.news_card_text) $('newsCardText').textContent = s.news_card_text;
            if (s.committee_card_text) $('committeeCardText').textContent = s.committee_card_text;
            if (s.footer_note) $('footerNote').textContent = s.footer_note;

            if (s.contact_email) {
                $('topbarEmail').href = `mailto:${s.contact_email}`;
                $('contactEmailText').href = `mailto:${s.contact_email}`;
                $('contactEmailText').textContent = s.contact_email;
            }
            if (s.contact_phone) {
                $('topbarPhone').href = `tel:${s.contact_phone}`;
                $('contactPhoneText').href = `tel:${s.contact_phone}`;
                $('contactPhoneText').textContent = s.contact_phone;
            }
            if (s.contact_address) {
                $('contactAddressText').textContent = s.contact_address;
            }
        } catch (err) {
            console.warn('Could not load site settings:', err.message);
        }
    }

    async function loadSummaryCounts() {
        try {
            const data = await apiGet('/api/public-summary');
            state.summaryCounts = {
                people: data.people_count || 0,
                documents: data.documents_count || 0,
                assignments: data.assignments_count || 0,
                news: data.news_count || 0,
                committees: data.committees_count || 0,
            };

            const totalAcad = state.summaryCounts.documents + state.summaryCounts.assignments;
            $('cardAcademicsCount').textContent =
                totalAcad > 0
                    ? `${state.summaryCounts.documents} PDFs • ${state.summaryCounts.assignments} Materials`
                    : 'Academic Hub';
            $('cardNewsCount').textContent = `${state.summaryCounts.news} Updates`;
            $('cardCommitteeCount').textContent = `${state.summaryCounts.committees} Committees`;

            if (metricsInView) {
                state.metricsAnimated = false;
                runMetricsAnimation();
            } else {
                // Pre-populate exact accessible values if reduced motion
                if (prefersReducedMotion) runMetricsAnimation();
            }
        } catch {
            // Keep unobtrusive
        }
    }

    async function populateSelect(selectEl, items, valueKey, labelKey, placeholder) {
        const current = selectEl.value;
        selectEl.innerHTML = `<option value="">${escapeHtml(placeholder)}</option>` +
            items.map((item) => {
                const v = typeof item === 'string' ? item : item[valueKey];
                const l = typeof item === 'string' ? item : item[labelKey];
                return `<option value="${escapeHtml(v)}">${escapeHtml(l)}</option>`;
            }).join('');
        if (current) selectEl.value = current;
    }

    async function loadCategories() {
        try {
            const [peopleCats, docCats] = await Promise.all([
                apiGet('/api/categories?scope=people'),
                apiGet('/api/categories?scope=document'),
            ]);
            populateSelect($('peopleCategoryFilter'), peopleCats.items || [], 'id', 'name', 'All Categories');
            populateSelect($('docsCategoryFilter'), docCats.items || [], 'id', 'name', 'All Categories');
        } catch {
            // Ignore silently
        }
    }

    // ---- People Directory & Featured Dean ----
    async function loadPeople() {
        const statusEl = $('peopleStatus');
        const gridEl = $('peopleGrid');
        setLoading(statusEl, gridEl, 'Loading people directory...');
        try {
            const params = new URLSearchParams({
                page: String(state.people.page),
                limit: '12',
            });
            if (state.people.search) params.set('search', state.people.search);
            if (state.people.category_id) params.set('category_id', state.people.category_id);
            if (state.people.department) params.set('department', state.people.department);

            const data = await apiGet(`/api/people?${params.toString()}`);
            clearStatus(statusEl);

            if (data.featured_dean) {
                state.featuredDean = data.featured_dean;
                const d = data.featured_dean;
                $('deanPhoto').src = d.photo_url || state.settings.dean_fallback_image_url || '/images/person-placeholder.svg';
                $('deanHeading').innerHTML = `${escapeHtml(d.full_name)}<br>${escapeHtml(d.designation || d.department)}`;
                $('deanMessagePreview').textContent =
                    d.message || d.bio || 'Welcome to the School of Engineering and Technology.';
            }

            if (data.departments) {
                populateSelect($('peopleDepartmentFilter'), data.departments, null, null, 'All Departments');
            }

            const total = data.pagination ? data.pagination.total : data.items.length;
            $('peopleCountBadge').textContent = `${total} ${total === 1 ? 'Member' : 'Members'}`;

            if (!data.items || data.items.length === 0) {
                statusEl.innerHTML = `<div class="empty-state">No people match your search. Try resetting filters or adding faculty in the Admin Dashboard.</div>`;
                gridEl.innerHTML = '';
                $('peoplePagination').innerHTML = '';
                return;
            }

            gridEl.innerHTML = data.items
                .map(
                    (p) => `
                <article class="person-card reveal" data-person-id="${p.id}" tabindex="0" role="button" aria-label="View profile of ${escapeHtml(p.full_name)}">
                    <img src="${escapeHtml(p.photo_url || '/images/person-placeholder.svg')}" alt="${escapeHtml(p.full_name)}" loading="lazy">
                    <h4>${escapeHtml(p.full_name)}</h4>
                    <div class="person-role">${escapeHtml(p.designation || 'Member')}</div>
                    <div class="person-dept">${escapeHtml(p.department || '')}</div>
                    ${p.category_name ? `<span class="pill${p.is_featured_dean ? ' pill-gold' : ''}">${escapeHtml(p.category_name)}</span>` : ''}
                    <span class="card-link" style="margin-top:auto;font-size:13px;">View Profile →</span>
                </article>`
                )
                .join('');

            const byId = new Map(data.items.map((p) => [String(p.id), p]));
            gridEl.querySelectorAll('.person-card').forEach((card) => {
                const open = () => openPersonModal(byId.get(card.dataset.personId));
                card.addEventListener('click', open);
                card.addEventListener('keydown', (e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        open();
                    }
                });
            });

            observeReveals(gridEl);
            renderPagination($('peoplePagination'), data.pagination, (page) => {
                state.people.page = page;
                loadPeople();
            });
        } catch (err) {
            statusEl.innerHTML = `<div class="error-state">${escapeHtml(err.message)}</div>`;
        }
    }

    $('readDeanMessageBtn').addEventListener('click', () => {
        if (state.featuredDean) {
            openPersonModal(state.featuredDean);
        } else {
            $('contact-section').scrollIntoView({ behavior: 'smooth' });
        }
    });

    // ---- Documents / PDFs ----
    async function loadDocuments() {
        const statusEl = $('docsStatus');
        const listEl = $('docsList');
        setLoading(statusEl, listEl, 'Loading documents...');
        try {
            const params = new URLSearchParams({
                page: String(state.docs.page),
                limit: '9',
            });
            if (state.docs.search) params.set('search', state.docs.search);
            if (state.docs.category_id) params.set('category_id', state.docs.category_id);
            if (state.docs.folder) params.set('folder', state.docs.folder);

            const data = await apiGet(`/api/documents?${params.toString()}`);
            clearStatus(statusEl);

            if (data.folders) {
                populateSelect($('docsFolderFilter'), data.folders, null, null, 'All Folders');
            }

            const total = data.pagination ? data.pagination.total : data.items.length;
            $('docsCountBadge').textContent = `${total} ${total === 1 ? 'Document' : 'Documents'}`;

            if (!data.items || data.items.length === 0) {
                statusEl.innerHTML = `<div class="empty-state">No PDF documents published yet. Upload PDFs from the Admin Dashboard to display them here.</div>`;
                listEl.innerHTML = '';
                $('docsPagination').innerHTML = '';
                return;
            }

            listEl.innerHTML = data.items
                .map(
                    (doc) => `
                <article class="resource-card reveal">
                    <div class="resource-card-top">
                        <h4>${escapeHtml(doc.title)}</h4>
                        <span class="pill pill-gold">v${escapeHtml(doc.version)}</span>
                    </div>
                    ${doc.description ? `<p>${escapeHtml(doc.description)}</p>` : ''}
                    <div class="resource-meta">
                        ${doc.category_name ? `<span>🏷 ${escapeHtml(doc.category_name)}</span>` : ''}
                        ${doc.folder_path ? `<span>📁 ${escapeHtml(doc.folder_path)}</span>` : ''}
                        ${doc.academic_year ? `<span>🎓 ${escapeHtml(doc.academic_year)}</span>` : ''}
                        <span>📄 ${escapeHtml(formatBytes(doc.file ? doc.file.size_bytes : 0))}</span>
                        <span>📅 ${escapeHtml(formatDate(doc.created_at))}</span>
                    </div>
                    <div class="resource-actions">
                        <button type="button" class="btn btn-sm btn-navy doc-preview-btn" data-doc-id="${doc.id}">View PDF</button>
                        <a class="btn btn-sm" href="${escapeHtml(doc.download_url)}">Download</a>
                    </div>
                </article>`
                )
                .join('');

            const byId = new Map(data.items.map((d) => [String(d.id), d]));
            listEl.querySelectorAll('.doc-preview-btn').forEach((btn) => {
                btn.addEventListener('click', () => {
                    const doc = byId.get(btn.dataset.docId);
                    if (doc) openPdfPreview(doc.title, doc.view_url, doc.download_url);
                });
            });

            observeReveals(listEl);
            renderPagination($('docsPagination'), data.pagination, (page) => {
                state.docs.page = page;
                loadDocuments();
            });
        } catch (err) {
            statusEl.innerHTML = `<div class="error-state">${escapeHtml(err.message)}</div>`;
        }
    }

    // ---- Assignments & Academic Materials ----
    async function loadAssignments() {
        const statusEl = $('assignmentsStatus');
        const listEl = $('assignmentsList');
        setLoading(statusEl, listEl, 'Loading assignments and materials...');
        try {
            const params = new URLSearchParams({
                page: String(state.assignments.page),
                limit: '9',
            });
            if (state.assignments.search) params.set('search', state.assignments.search);
            if (state.assignments.material_type) params.set('material_type', state.assignments.material_type);
            if (state.assignments.semester) params.set('semester', state.assignments.semester);
            if (state.assignments.subject) params.set('subject', state.assignments.subject);

            const data = await apiGet(`/api/assignments?${params.toString()}`);
            clearStatus(statusEl);

            if (data.semesters) populateSelect($('assignmentsSemesterFilter'), data.semesters, null, null, 'All Semesters');
            if (data.subjects) populateSelect($('assignmentsSubjectFilter'), data.subjects, null, null, 'All Subjects');

            const total = data.pagination ? data.pagination.total : data.items.length;
            $('assignmentsCountBadge').textContent = `${total} ${total === 1 ? 'Material' : 'Materials'}`;

            if (!data.items || data.items.length === 0) {
                statusEl.innerHTML = `<div class="empty-state">No assignments or academic materials found. Add materials through the Admin Dashboard.</div>`;
                listEl.innerHTML = '';
                $('assignmentsPagination').innerHTML = '';
                return;
            }

            listEl.innerHTML = data.items
                .map((a) => {
                    const isPdf = a.primary_file && a.primary_file.mime_type === 'application/pdf';
                    const attachmentsHtml =
                        a.attachments && a.attachments.length > 0
                            ? `<div class="attachment-list">
                                <strong style="font-size:12px;color:#102b4e;">Supporting Files:</strong>
                                ${a.attachments
                                    .map(
                                        (att) => `
                                    <div class="attachment-item">
                                        <span>${escapeHtml(att.label)} (${escapeHtml(formatBytes(att.size_bytes))})</span>
                                        <a href="${escapeHtml(att.download_url)}">Download</a>
                                    </div>`
                                    )
                                    .join('')}
                               </div>`
                            : '';

                    return `
                    <article class="resource-card reveal">
                        <div class="resource-card-top">
                            <h4>${escapeHtml(a.title)}</h4>
                            <span class="pill">${escapeHtml(MATERIAL_LABELS[a.material_type] || a.material_type)}</span>
                        </div>
                        <div class="resource-meta">
                            ${a.subject ? `<span>📘 ${escapeHtml(a.subject)}${a.course_code ? ` (${escapeHtml(a.course_code)})` : ''}</span>` : ''}
                            ${a.semester ? `<span>🎓 ${escapeHtml(a.semester)}</span>` : ''}
                            ${a.deadline ? `<span style="color:#a64400;font-weight:bold;">⏰ Due: ${escapeHtml(formatDate(a.deadline))}</span>` : ''}
                            ${a.max_marks ? `<span>★ Max Marks: ${escapeHtml(a.max_marks)}</span>` : ''}
                        </div>
                        ${a.description ? `<p>${escapeHtml(a.description)}</p>` : ''}
                        ${attachmentsHtml}
                        <div class="resource-actions">
                            ${isPdf ? `<button type="button" class="btn btn-sm btn-navy assgn-preview-btn" data-id="${a.id}">View PDF</button>` : ''}
                            ${a.primary_file ? `<a class="btn btn-sm" href="${escapeHtml(a.primary_file.download_url)}">Download (${escapeHtml(formatBytes(a.primary_file.size_bytes))})</a>` : ''}
                            <button type="button" class="btn btn-sm btn-secondary assgn-detail-btn" data-id="${a.id}">Details</button>
                        </div>
                    </article>`;
                })
                .join('');

            const byId = new Map(data.items.map((a) => [String(a.id), a]));
            listEl.querySelectorAll('.assgn-preview-btn').forEach((btn) => {
                btn.addEventListener('click', () => {
                    const a = byId.get(btn.dataset.id);
                    if (a && a.primary_file) {
                        openPdfPreview(a.title, a.primary_file.view_url, a.primary_file.download_url);
                    }
                });
            });
            listEl.querySelectorAll('.assgn-detail-btn').forEach((btn) => {
                btn.addEventListener('click', () => {
                    const a = byId.get(btn.dataset.id);
                    if (!a) return;
                    openModal(
                        a.title,
                        `
                        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px;">
                            <span class="pill pill-gold">${escapeHtml(MATERIAL_LABELS[a.material_type] || a.material_type)}</span>
                            ${a.semester ? `<span class="pill">${escapeHtml(a.semester)}</span>` : ''}
                            ${a.subject ? `<span class="pill">${escapeHtml(a.subject)}</span>` : ''}
                        </div>
                        ${a.deadline ? `<p style="margin-bottom:8px;"><strong>Deadline:</strong> ${escapeHtml(formatDate(a.deadline))}</p>` : ''}
                        ${a.max_marks ? `<p style="margin-bottom:8px;"><strong>Max Marks:</strong> ${escapeHtml(a.max_marks)}</p>` : ''}
                        ${a.description ? `<p style="margin-bottom:12px;white-space:pre-line;color:#243247;">${escapeHtml(a.description)}</p>` : ''}
                        ${a.instructions ? `<div style="background:#f3f6fa;padding:12px;border-left:4px solid #eab548;margin-bottom:12px;"><strong>Instructions</strong><p style="white-space:pre-line;">${escapeHtml(a.instructions)}</p></div>` : ''}
                        ${a.primary_file ? `<a class="btn btn-sm" href="${escapeHtml(a.primary_file.download_url)}">Download ${escapeHtml(a.primary_file.original_name)}</a>` : ''}
                        `
                    );
                });
            });

            observeReveals(listEl);
            renderPagination($('assignmentsPagination'), data.pagination, (page) => {
                state.assignments.page = page;
                loadAssignments();
            });
        } catch (err) {
            statusEl.innerHTML = `<div class="error-state">${escapeHtml(err.message)}</div>`;
        }
    }

    // ---- News & Events ----
    async function loadNews() {
        const statusEl = $('newsStatus');
        const gridEl = $('newsGrid');
        setLoading(statusEl, gridEl, 'Loading news and events...');
        try {
            const params = new URLSearchParams({
                page: String(state.news.page),
                limit: '6',
            });
            if (state.news.search) params.set('search', state.news.search);
            if (state.news.event_type) params.set('event_type', state.news.event_type);

            const data = await apiGet(`/api/news?${params.toString()}`);
            clearStatus(statusEl);

            const total = data.pagination ? data.pagination.total : data.items.length;
            $('newsCountBadge').textContent = `${total} ${total === 1 ? 'Update' : 'Updates'}`;

            if (!data.items || data.items.length === 0) {
                statusEl.innerHTML = `<div class="empty-state">No news or events posted yet. Publish announcements from the Admin Dashboard.</div>`;
                gridEl.innerHTML = '';
                $('newsPagination').innerHTML = '';
                return;
            }

            gridEl.innerHTML = data.items
                .map(
                    (n) => `
                <article class="news-card reveal">
                    ${n.image_url ? `<img class="news-card-img" src="${escapeHtml(n.image_url)}" alt="${escapeHtml(n.title)}" loading="lazy">` : ''}
                    <div class="news-card-body">
                        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                            <span class="pill pill-gold">${escapeHtml(EVENT_LABELS[n.event_type] || n.event_type)}</span>
                            <span style="font-size:12px;color:#65758a;">${escapeHtml(formatDate(n.event_date || n.created_at))}</span>
                        </div>
                        <h4>${escapeHtml(n.title)}</h4>
                        <p>${escapeHtml(n.summary || (n.content || '').slice(0, 140))}</p>
                        ${n.location ? `<span style="font-size:12px;color:#65758a;">📍 ${escapeHtml(n.location)}</span>` : ''}
                        <div style="margin-top:auto;padding-top:10px;">
                            <button type="button" class="btn btn-sm btn-secondary news-read-btn" data-id="${n.id}">Read More →</button>
                        </div>
                    </div>
                </article>`
                )
                .join('');

            const byId = new Map(data.items.map((n) => [String(n.id), n]));
            gridEl.querySelectorAll('.news-read-btn').forEach((btn) => {
                btn.addEventListener('click', () => openNewsModal(byId.get(btn.dataset.id)));
            });

            observeReveals(gridEl);
            renderPagination($('newsPagination'), data.pagination, (page) => {
                state.news.page = page;
                loadNews();
            });
        } catch (err) {
            statusEl.innerHTML = `<div class="error-state">${escapeHtml(err.message)}</div>`;
        }
    }

    // ---- Committees ----
    async function loadCommittees() {
        const statusEl = $('committeeStatus');
        const gridEl = $('committeeGrid');
        setLoading(statusEl, gridEl, 'Loading committees...');
        try {
            const data = await apiGet('/api/committees?limit=50');
            clearStatus(statusEl);

            const total = data.pagination ? data.pagination.total : data.items.length;
            $('committeeCountBadge').textContent = `${total} ${total === 1 ? 'Committee' : 'Committees'}`;

            if (!data.items || data.items.length === 0) {
                statusEl.innerHTML = `<div class="empty-state">No committees added yet. Manage committees from the Admin Dashboard.</div>`;
                gridEl.innerHTML = '';
                return;
            }

            gridEl.innerHTML = data.items
                .map(
                    (c) => `
                <article class="card reveal">
                    <div>
                        ${c.category_name ? `<span class="pill" style="margin-bottom:8px;">${escapeHtml(c.category_name)}</span>` : ''}
                        <h3>${escapeHtml(c.name)}</h3>
                        ${c.description ? `<p style="margin-bottom:10px;">${escapeHtml(c.description)}</p>` : ''}
                        ${c.chairperson_name ? `<p style="font-size:13px;color:#243247;"><strong>Chairperson:</strong> ${escapeHtml(c.chairperson_name)}</p>` : ''}
                        ${c.meeting_schedule ? `<p style="font-size:13px;color:#637186;"><strong>Schedule:</strong> ${escapeHtml(c.meeting_schedule)}</p>` : ''}
                        ${c.contact_email ? `<p style="font-size:13px;"><a href="mailto:${escapeHtml(c.contact_email)}" style="color:#174a78;font-weight:bold;">${escapeHtml(c.contact_email)}</a></p>` : ''}
                    </div>
                    <div class="card-actions">
                        <button type="button" class="btn btn-sm btn-secondary committee-detail-btn" data-id="${c.id}">View Details</button>
                        ${c.document ? `<a class="btn btn-sm" href="${escapeHtml(c.document.download_url)}">Document</a>` : ''}
                    </div>
                </article>`
                )
                .join('');

            const byId = new Map(data.items.map((c) => [String(c.id), c]));
            gridEl.querySelectorAll('.committee-detail-btn').forEach((btn) => {
                btn.addEventListener('click', () => {
                    const c = byId.get(btn.dataset.id);
                    if (!c) return;
                    openModal(
                        c.name,
                        `
                        ${c.description ? `<p style="margin-bottom:12px;color:#243247;">${escapeHtml(c.description)}</p>` : ''}
                        ${c.chairperson_name ? `<p style="margin-bottom:6px;"><strong>Chairperson:</strong> ${escapeHtml(c.chairperson_name)}</p>` : ''}
                        ${c.meeting_schedule ? `<p style="margin-bottom:6px;"><strong>Meeting Schedule:</strong> ${escapeHtml(c.meeting_schedule)}</p>` : ''}
                        ${c.contact_email ? `<p style="margin-bottom:6px;"><strong>Contact:</strong> <a href="mailto:${escapeHtml(c.contact_email)}" style="color:#174a78;font-weight:bold;">${escapeHtml(c.contact_email)}</a></p>` : ''}
                        ${c.members_text ? `<div style="margin-top:12px;background:#f3f6fa;padding:12px;border-left:4px solid #eab548;"><strong>Members</strong><p style="white-space:pre-line;margin-top:4px;">${escapeHtml(c.members_text)}</p></div>` : ''}
                        ${c.document ? `<div style="margin-top:14px;"><a class="btn btn-sm" href="${escapeHtml(c.document.download_url)}">Download ${escapeHtml(c.document.original_name)}</a></div>` : ''}
                        `
                    );
                });
            });

            observeReveals(gridEl);
        } catch (err) {
            statusEl.innerHTML = `<div class="error-state">${escapeHtml(err.message)}</div>`;
        }
    }

    // ---- Global Website Search ----
    $('searchForm').addEventListener('submit', async (event) => {
        event.preventDefault();
        const query = $('searchInput').value.trim();
        if (!query) {
            showToast('Please enter something to search.', true);
            return;
        }

        openModal(
            `Search Results for "${query}"`,
            `<div class="loading-state"><span class="spinner"></span>Searching portal...</div>`
        );

        try {
            const data = await apiGet(`/api/search?q=${encodeURIComponent(query)}`);
            const groups = [];

            if (data.people.length) {
                groups.push(
                    `<div class="search-result-group"><h4>People (${data.people.length})</h4>` +
                        data.people
                            .map(
                                (p) => `
                            <div class="search-result-item">
                                <div><strong>${escapeHtml(p.full_name)}</strong><div style="font-size:12px;color:#637186;">${escapeHtml(p.designation)} ${p.department ? '• ' + escapeHtml(p.department) : ''}</div></div>
                                <a class="btn btn-sm btn-secondary" href="#people" data-close-modal="1">View</a>
                            </div>`
                            )
                            .join('') +
                        `</div>`
                );
            }

            if (data.documents.length) {
                groups.push(
                    `<div class="search-result-group"><h4>Documents &amp; PDFs (${data.documents.length})</h4>` +
                        data.documents
                            .map(
                                (d) => `
                            <div class="search-result-item">
                                <div><strong>${escapeHtml(d.title)}</strong><div style="font-size:12px;color:#637186;">v${escapeHtml(d.version)} • ${escapeHtml(formatBytes(d.size_bytes))}</div></div>
                                <div style="display:flex;gap:6px;">
                                    <a class="btn btn-sm btn-navy" href="${escapeHtml(d.view_url)}" target="_blank" rel="noopener">Open</a>
                                    <a class="btn btn-sm" href="${escapeHtml(d.download_url)}">Download</a>
                                </div>
                            </div>`
                            )
                            .join('') +
                        `</div>`
                );
            }

            if (data.assignments.length) {
                groups.push(
                    `<div class="search-result-group"><h4>Assignments &amp; Materials (${data.assignments.length})</h4>` +
                        data.assignments
                            .map(
                                (a) => `
                            <div class="search-result-item">
                                <div><strong>${escapeHtml(a.title)}</strong><div style="font-size:12px;color:#637186;">${escapeHtml(a.subject)} ${a.semester ? '• ' + escapeHtml(a.semester) : ''}</div></div>
                                ${a.download_url ? `<a class="btn btn-sm" href="${escapeHtml(a.download_url)}">Download</a>` : `<a class="btn btn-sm btn-secondary" href="#assignments" data-close-modal="1">View</a>`}
                            </div>`
                            )
                            .join('') +
                        `</div>`
                );
            }

            if (data.news.length) {
                groups.push(
                    `<div class="search-result-group"><h4>News &amp; Events (${data.news.length})</h4>` +
                        data.news
                            .map(
                                (n) => `
                            <div class="search-result-item">
                                <div><strong>${escapeHtml(n.title)}</strong><div style="font-size:12px;color:#637186;">${escapeHtml(EVENT_LABELS[n.event_type] || n.event_type)} ${n.event_date ? '• ' + escapeHtml(formatDate(n.event_date)) : ''}</div></div>
                                <a class="btn btn-sm btn-secondary" href="#news-section" data-close-modal="1">View</a>
                            </div>`
                            )
                            .join('') +
                        `</div>`
                );
            }

            if (data.committees.length) {
                groups.push(
                    `<div class="search-result-group"><h4>Committees (${data.committees.length})</h4>` +
                        data.committees
                            .map(
                                (c) => `
                            <div class="search-result-item">
                                <div><strong>${escapeHtml(c.name)}</strong><div style="font-size:12px;color:#637186;">${escapeHtml(c.chairperson_name || c.description || '')}</div></div>
                                <a class="btn btn-sm btn-secondary" href="#committee-section" data-close-modal="1">View</a>
                            </div>`
                            )
                            .join('') +
                        `</div>`
                );
            }

            if (!groups.length) {
                const qLower = query.toLowerCase();
                const sections = Array.from(document.querySelectorAll('main section, footer'));
                const matched = sections.find((sec) => sec.innerText.toLowerCase().includes(qLower));
                if (matched) {
                    closeModal();
                    matched.scrollIntoView({ behavior: 'smooth', block: 'start' });
                    showToast(`Jumped to matching section for "${query}".`);
                    return;
                }
                modalBody.innerHTML = `<div class="empty-state">No results found for "${escapeHtml(query)}". Try searching for Faculty, Syllabus, Assignment, or Events.</div>`;
                return;
            }

            modalBody.innerHTML = groups.join('');
            modalBody.querySelectorAll('[data-close-modal]').forEach((el) => {
                el.addEventListener('click', closeModal);
            });
        } catch (err) {
            modalBody.innerHTML = `<div class="error-state">${escapeHtml(err.message)}</div>`;
        }
    });

    // ---- Accessibility Modal ----
    $('accessibilityLink').addEventListener('click', (e) => {
        e.preventDefault();
        const note =
            state.settings.accessibility_note ||
            'This portal supports keyboard navigation, adjustable text size, and high-contrast viewing.';
        openModal(
            'Accessibility Options',
            `
            <p style="color:#637186;margin-bottom:16px;">${escapeHtml(note)}</p>
            <div style="display:flex;flex-direction:column;gap:14px;">
                <div>
                    <strong style="color:#102b4e;display:block;margin-bottom:8px;">Text Size</strong>
                    <div style="display:flex;gap:8px;flex-wrap:wrap;">
                        <button type="button" class="btn btn-sm btn-secondary" id="fontNormalBtn">Normal (100%)</button>
                        <button type="button" class="btn btn-sm btn-secondary" id="fontLgBtn">Large (112%)</button>
                        <button type="button" class="btn btn-sm btn-secondary" id="fontXlBtn">Larger (125%)</button>
                    </div>
                </div>
                <div>
                    <strong style="color:#102b4e;display:block;margin-bottom:8px;">Contrast Mode</strong>
                    <button type="button" class="btn btn-sm btn-navy" id="toggleContrastBtn">Toggle High Contrast</button>
                </div>
            </div>
            `
        );
        $('fontNormalBtn').addEventListener('click', () => {
            document.documentElement.classList.remove('font-lg', 'font-xl');
            showToast('Text size reset to normal.');
        });
        $('fontLgBtn').addEventListener('click', () => {
            document.documentElement.classList.remove('font-xl');
            document.documentElement.classList.add('font-lg');
            showToast('Text size set to large.');
        });
        $('fontXlBtn').addEventListener('click', () => {
            document.documentElement.classList.remove('font-lg');
            document.documentElement.classList.add('font-xl');
            showToast('Text size set to larger.');
        });
        $('toggleContrastBtn').addEventListener('click', () => {
            document.documentElement.classList.toggle('high-contrast');
            showToast('Contrast mode updated.');
        });
    });

    // ---- Interactive Summary Cards ----
    document.querySelectorAll('.card-interactive[data-scroll-target]').forEach((card) => {
        card.addEventListener('click', (e) => {
            if (e.target.closest('a')) return;
            const target = document.querySelector(card.dataset.scrollTarget);
            if (target) target.scrollIntoView({ behavior: 'smooth' });
        });
    });

    // ---- Contact Form ----
    $('contactForm').addEventListener('submit', async (e) => {
        e.preventDefault();
        const btn = $('contactSubmitBtn');
        const feedback = $('contactFeedback');
        feedback.textContent = '';
        feedback.className = 'form-feedback';

        const payload = {
            name: $('contactName').value.trim(),
            email: $('contactEmail').value.trim(),
            phone: $('contactPhone').value.trim(),
            subject: $('contactSubject').value.trim(),
            message: $('contactMessage').value.trim(),
        };

        btn.disabled = true;
        btn.textContent = 'Sending...';
        try {
            const res = await fetch('/api/contacts', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.error || 'Could not send message.');

            feedback.textContent = data.message || 'Message sent successfully!';
            feedback.className = 'form-feedback ok';
            showToast('Your message has been sent.');
            e.target.reset();
        } catch (err) {
            feedback.textContent = err.message;
            feedback.className = 'form-feedback err';
            showToast(err.message, true);
        } finally {
            btn.disabled = false;
            btn.textContent = 'Send Message →';
        }
    });

    // ---- Filter Listeners ----
    $('peopleSearchInput').addEventListener(
        'input',
        debounce((e) => {
            state.people.search = e.target.value.trim();
            state.people.page = 1;
            loadPeople();
        })
    );
    $('peopleCategoryFilter').addEventListener('change', (e) => {
        state.people.category_id = e.target.value;
        state.people.page = 1;
        loadPeople();
    });
    $('peopleDepartmentFilter').addEventListener('change', (e) => {
        state.people.department = e.target.value;
        state.people.page = 1;
        loadPeople();
    });
    $('peopleClearBtn').addEventListener('click', () => {
        state.people = { page: 1, search: '', category_id: '', department: '' };
        $('peopleSearchInput').value = '';
        $('peopleCategoryFilter').value = '';
        $('peopleDepartmentFilter').value = '';
        loadPeople();
    });

    $('docsSearchInput').addEventListener(
        'input',
        debounce((e) => {
            state.docs.search = e.target.value.trim();
            state.docs.page = 1;
            loadDocuments();
        })
    );
    $('docsCategoryFilter').addEventListener('change', (e) => {
        state.docs.category_id = e.target.value;
        state.docs.page = 1;
        loadDocuments();
    });
    $('docsFolderFilter').addEventListener('change', (e) => {
        state.docs.folder = e.target.value;
        state.docs.page = 1;
        loadDocuments();
    });
    $('docsClearBtn').addEventListener('click', () => {
        state.docs = { page: 1, search: '', category_id: '', folder: '' };
        $('docsSearchInput').value = '';
        $('docsCategoryFilter').value = '';
        $('docsFolderFilter').value = '';
        loadDocuments();
    });

    $('assignmentsSearchInput').addEventListener(
        'input',
        debounce((e) => {
            state.assignments.search = e.target.value.trim();
            state.assignments.page = 1;
            loadAssignments();
        })
    );
    $('assignmentsTypeFilter').addEventListener('change', (e) => {
        state.assignments.material_type = e.target.value;
        state.assignments.page = 1;
        loadAssignments();
    });
    $('assignmentsSemesterFilter').addEventListener('change', (e) => {
        state.assignments.semester = e.target.value;
        state.assignments.page = 1;
        loadAssignments();
    });
    $('assignmentsSubjectFilter').addEventListener('change', (e) => {
        state.assignments.subject = e.target.value;
        state.assignments.page = 1;
        loadAssignments();
    });
    $('assignmentsClearBtn').addEventListener('click', () => {
        state.assignments = { page: 1, search: '', material_type: '', semester: '', subject: '' };
        $('assignmentsSearchInput').value = '';
        $('assignmentsTypeFilter').value = '';
        $('assignmentsSemesterFilter').value = '';
        $('assignmentsSubjectFilter').value = '';
        loadAssignments();
    });

    $('newsSearchInput').addEventListener(
        'input',
        debounce((e) => {
            state.news.search = e.target.value.trim();
            state.news.page = 1;
            loadNews();
        })
    );
    $('newsTypeFilter').addEventListener('change', (e) => {
        state.news.event_type = e.target.value;
        state.news.page = 1;
        loadNews();
    });
    $('newsClearBtn').addEventListener('click', () => {
        state.news = { page: 1, search: '', event_type: '' };
        $('newsSearchInput').value = '';
        $('newsTypeFilter').value = '';
        loadNews();
    });

    // ---- Initial Bootstrap ----
    loadSettings().then(() => {
        loadPeople();
    });
    loadCategories();
    loadSummaryCounts();
    loadDocuments();
    loadAssignments();
    loadNews();
    loadCommittees();
})();
