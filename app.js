(() => {
  const cfg = window.UNIT_CONFIG || {};
  const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const KEY_EPISODE_SLUGS = [
    {
      match: 'operacziyi-vivaldi',
      badge: 'ОПЕРАЦІЯ «ВІВАЛЬДІ»',
      direction: 'Середнє · Ізюмський напрямок',
      isHero: true,
    },
    {
      match: 'do-shandrygolovogo',
      badge: 'ШАНДРИГОЛОВЕ',
      direction: 'Лиманщина · Інфільтрація',
      isHero: false,
    },
    {
      match: 'chornyj-zherebecz',
      badge: 'ЧОРНИЙ ЖЕРЕБЕЦЬ',
      direction: 'Вогневий контроль переправ',
      isHero: false,
    },
    {
      match: 'rozibraly-vorozhi-tanky',
      badge: 'ТАНКИ ТА АРТИЛЕРІЯ',
      direction: 'Лиманський напрямок · БПЛА',
      isHero: false,
    },
  ];

  let allItems = [];
  let activeRole = 'all';
  let searchQuery = '';
  let currentDrawerIndex = -1;
  let lastTriggerEl = null;

  const ICON_ARROW = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>';
  const ICON_EXTERNAL = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8"/></svg>';

  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // Mobile nav
  const navToggle = document.getElementById('nav-toggle');
  const mobileNav = document.getElementById('mobile-nav');
  if (navToggle && mobileNav) {
    navToggle.addEventListener('click', () => {
      const open = !mobileNav.hidden;
      mobileNav.hidden = open;
      navToggle.setAttribute('aria-expanded', String(!open));
    });
    mobileNav.querySelectorAll('a').forEach((link) => {
      link.addEventListener('click', () => {
        mobileNav.hidden = true;
        navToggle.setAttribute('aria-expanded', 'false');
      });
    });
  }

  // Reading progress & Hero parallax
  const progressBar = document.getElementById('reading-progress');
  const heroParallaxImg = document.getElementById('hero-parallax-img');
  let ticking = false;

  function onScroll() {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => {
      const scrollTop = window.scrollY || document.documentElement.scrollTop;
      const docHeight = document.documentElement.scrollHeight - window.innerHeight;
      if (progressBar && docHeight > 0) {
        const pct = Math.min(100, Math.max(0, (scrollTop / docHeight) * 100));
        progressBar.style.width = `${pct.toFixed(2)}%`;
      }
      if (heroParallaxImg && !prefersReducedMotion && scrollTop < window.innerHeight * 1.2) {
        heroParallaxImg.style.transform = `translate3d(0, ${(scrollTop * 0.16).toFixed(1)}px, 0)`;
      }
      ticking = false;
    });
  }
  window.addEventListener('scroll', onScroll, { passive: true });

  // Active nav highlighting
  const navLinks = Array.from(document.querySelectorAll('.site-nav a[data-nav]'));
  const observedSections = navLinks
    .map((a) => document.getElementById(a.dataset.nav))
    .filter(Boolean);

  if ('IntersectionObserver' in window && observedSections.length) {
    const navObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            const id = entry.target.id;
            navLinks.forEach((a) => {
              a.classList.toggle('is-active', a.dataset.nav === id);
            });
          }
        });
      },
      { rootMargin: '-35% 0px -55% 0px' }
    );
    observedSections.forEach((sec) => navObserver.observe(sec));
  }

  // Scroll reveal
  let revealObserver = null;
  function initReveals() {
    const els = document.querySelectorAll('.reveal:not(.is-visible)');
    if (prefersReducedMotion || !('IntersectionObserver' in window)) {
      els.forEach((el) => el.classList.add('is-visible'));
      return;
    }
    if (!revealObserver) {
      revealObserver = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              entry.target.classList.add('is-visible');
              revealObserver.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.08, rootMargin: '0px 0px -24px 0px' }
      );
    }
    els.forEach((el) => revealObserver.observe(el));
  }

  // Count-up animation
  function animateCount(el, target) {
    if (!el) return;
    if (prefersReducedMotion) {
      el.textContent = String(target);
      return;
    }
    const duration = 650;
    const start = performance.now();
    function step(now) {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      el.textContent = String(Math.round(target * eased));
      if (t < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  // Config application for Join section
  function applyConfig() {
    const recNote = document.getElementById('recruiting-note');
    const recAction = document.getElementById('recruiting-action');
    if (recNote && cfg.recruiting?.contactNote) {
      recNote.textContent = cfg.recruiting.contactNote;
    }
    if (recAction) {
      if (cfg.recruiting?.url) {
        recAction.innerHTML = `<a class="btn btn-primary" href="${escapeHtml(cfg.recruiting.url)}" target="_blank" rel="noopener noreferrer"><span>${escapeHtml(cfg.recruiting.label)}</span>${ICON_EXTERNAL}</a>`;
      } else {
        recAction.innerHTML = `<div class="status-box">Очікує погодження пресслужби</div>`;
      }
    }

    const supNote = document.getElementById('support-note');
    const supAction = document.getElementById('support-action');
    if (supNote && cfg.support?.note) {
      supNote.textContent = cfg.support.note;
    }
    if (supAction) {
      if (cfg.support?.url) {
        supAction.innerHTML = `<a class="btn btn-secondary" href="${escapeHtml(cfg.support.url)}" target="_blank" rel="noopener noreferrer"><span>${escapeHtml(cfg.support.label)}</span>${ICON_EXTERNAL}</a>`;
      } else {
        supAction.innerHTML = `<div class="status-box">Очікує верифікації командуванням</div>`;
      }
    }

    const socialsList = document.getElementById('socials-list');
    if (socialsList && Array.isArray(cfg.socials)) {
      socialsList.innerHTML = cfg.socials
        .map((s) => {
          if (s.url) {
            return `<li><a class="inline-link" href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer"><span>${escapeHtml(s.name)}</span>${ICON_EXTERNAL}</a></li>`;
          }
          return `<li><span>${escapeHtml(s.name)}</span><span class="mono" style="color:var(--text-muted)">Очікує погодження</span></li>`;
        })
        .join('');
    }
  }

  // Render Key Operations Bento
  function renderKeyOperations() {
    const grid = document.getElementById('key-operations-grid');
    if (!grid) return;

    const cards = KEY_EPISODE_SLUGS.map((spec, idx) => {
      const itemIndex = allItems.findIndex((it) => (it.source_url || '').includes(spec.match));
      if (itemIndex === -1) return '';
      const item = allItems[itemIndex];
      const img = item.local_image || './assets/ops/op-04.webp';
      const tags = (item.unit_roles || []).slice(0, 3);
      const excerpt = item.excerpt || item.summary_uk || '';
      const stagger = `style="transition-delay: ${idx * 70}ms"`;

      return `
        <article class="op-card ${spec.isHero ? 'op-card--hero' : ''} reveal" ${stagger}>
          <div class="op-card-media">
            <img src="${escapeHtml(img)}" alt="${escapeHtml(item.title_uk)}" class="op-card-img" loading="${spec.isHero ? 'eager' : 'lazy'}">
            <span class="op-photo-attr">Фото: АрміяInform (CC BY 4.0)</span>
          </div>
          <div class="op-card-body">
            <div>
              <div class="op-card-meta mono tabular">
                <span class="op-badge">${escapeHtml(spec.badge)}</span>
                <span>${escapeHtml(item.published_date)}</span>
                <span>· ${escapeHtml(spec.direction)}</span>
              </div>
              <h3 class="op-card-title">${escapeHtml(item.title_uk)}</h3>
              <p class="op-card-excerpt">${escapeHtml(excerpt)}</p>
              ${tags.length ? `<div class="op-card-tags">${tags.map((t) => `<span class="tag-pill">${escapeHtml(t)}</span>`).join('')}</div>` : ''}
            </div>
            <div class="op-card-footer">
              <button type="button" class="op-open-btn" data-open-dossier="${itemIndex}">
                <span>Відкрити розбір</span>
                ${ICON_ARROW}
              </button>
              <a href="${escapeHtml(item.source_url)}" target="_blank" rel="noopener noreferrer" class="inline-link mono" style="font-size:0.76rem">
                <span>Джерело</span>${ICON_EXTERNAL}
              </a>
            </div>
          </div>
        </article>
      `;
    }).join('');

    grid.innerHTML = cards;
    initReveals();
  }

  // Render Role Filters
  function renderFilters() {
    const wrap = document.getElementById('role-filters');
    if (!wrap) return;

    const roleSet = new Set();
    allItems.forEach((it) => {
      (it.unit_roles || []).forEach((r) => roleSet.add(r));
    });

    const roles = ['all', ...Array.from(roleSet)];
    wrap.innerHTML = roles
      .map((role) => {
        const label = role === 'all' ? 'Усі' : role;
        const active = role === activeRole ? 'is-active' : '';
        return `<button type="button" class="filter-pill ${active}" data-role="${escapeHtml(role)}">${escapeHtml(label)}</button>`;
      })
      .join('');

    wrap.querySelectorAll('.filter-pill').forEach((btn) => {
      btn.addEventListener('click', () => {
        activeRole = btn.dataset.role;
        renderFilters();
        renderChronicle();
      });
    });
  }

  // Render Chronicle
  function renderChronicle() {
    const list = document.getElementById('chronicle-list');
    const countEl = document.getElementById('chronicle-count');
    if (!list) return;

    const q = searchQuery.trim().toLowerCase();
    const filtered = allItems
      .map((item, idx) => ({ item, idx }))
      .filter(({ item }) => {
        if (activeRole !== 'all') {
          if (!(item.unit_roles || []).includes(activeRole)) return false;
        }
        if (!q) return true;
        const haystack = [
          item.title_uk,
          item.summary_uk,
          item.excerpt,
          item.direction,
          ...(item.locations || []),
          ...(item.unit_roles || []),
        ]
          .filter(Boolean)
          .join(' ')
          .toLowerCase();
        return haystack.includes(q);
      });

    if (countEl) {
      countEl.textContent = `Знайдено: ${filtered.length} з ${allItems.length}`;
    }

    if (!filtered.length) {
      list.innerHTML = `<div class="chronicle-empty">За вашим запитом публікацій не знайдено.</div>`;
      return;
    }

    list.innerHTML = filtered
      .map(({ item, idx }) => {
        const thumb = item.local_image || './assets/ops/op-02.webp';
        const loc = (item.locations && item.locations.length ? item.locations.join(', ') : item.direction) || 'Лиманський напрямок';
        return `
          <article class="chronicle-row">
            <img src="${escapeHtml(thumb)}" alt="${escapeHtml(item.title_uk)}" class="chronicle-thumb" loading="lazy">
            <div class="chronicle-info">
              <div class="chronicle-meta mono tabular">
                <span>${escapeHtml(item.published_date)}</span>
                <span>· ${escapeHtml(loc)}</span>
                <span>· Фото: АрміяInform (CC BY 4.0)</span>
              </div>
              <h3 class="chronicle-title">${escapeHtml(item.title_uk)}</h3>
              <p class="chronicle-summary">${escapeHtml(item.summary_uk || item.excerpt || '')}</p>
            </div>
            <div class="chronicle-actions">
              <button type="button" class="btn btn-secondary btn-sm" data-open-dossier="${idx}">
                <span>Розбір</span>${ICON_ARROW}
              </button>
            </div>
          </article>
        `;
      })
      .join('');
  }

  // Dossier Drawer
  const drawer = document.getElementById('dossier-drawer');
  const drawerClose = document.getElementById('drawer-close');
  const drawerPrev = document.getElementById('drawer-prev');
  const drawerNext = document.getElementById('drawer-next');

  function openDrawer(index, triggerEl) {
    if (!drawer || index < 0 || index >= allItems.length) return;
    currentDrawerIndex = index;
    lastTriggerEl = triggerEl || document.activeElement;
    const item = allItems[index];

    document.getElementById('drawer-date').textContent = item.published_date || '';
    const loc = (item.locations && item.locations.length ? item.locations.join(', ') : item.direction) || 'Лиманський напрямок';
    document.getElementById('drawer-direction').textContent = loc;
    document.getElementById('drawer-title').textContent = item.title_uk || '';

    const tagsEl = document.getElementById('drawer-tags');
    const roles = item.unit_roles || [];
    tagsEl.innerHTML = roles.map((r) => `<span class="tag-pill">${escapeHtml(r)}</span>`).join('');

    const galleryEl = document.getElementById('drawer-gallery');
    const gallery = item.gallery && item.gallery.length ? item.gallery : (item.local_image ? [{ src: item.local_image, alt: item.title_uk }] : []);
    galleryEl.innerHTML = gallery
      .map(
        (g) => `
        <figure class="drawer-gallery-item">
          <img src="${escapeHtml(g.src)}" alt="${escapeHtml(g.alt || item.title_uk)}" data-lightbox-src="${escapeHtml(g.src)}" data-lightbox-caption="${escapeHtml((g.alt || item.title_uk) + ' — Фото: АрміяInform (CC BY 4.0)')}">
          <figcaption class="drawer-gallery-attr">Фото: АрміяInform (CC BY 4.0)</figcaption>
        </figure>
      `
      )
      .join('');

    const quoteEl = document.getElementById('drawer-quote');
    if (item.evidence_quote) {
      quoteEl.textContent = `«${item.evidence_quote.replace(/^«|»$/g, '')}»`;
      quoteEl.hidden = false;
    } else {
      quoteEl.hidden = true;
    }

    const factsWrap = document.getElementById('drawer-facts-wrap');
    const factsEl = document.getElementById('drawer-facts');
    const facts = item.key_facts || [];
    if (facts.length) {
      factsEl.innerHTML = facts.map((f) => `<li>${escapeHtml(f)}</li>`).join('');
      factsWrap.hidden = false;
    } else {
      factsWrap.hidden = true;
    }

    const textEl = document.getElementById('drawer-text');
    const paras = item.full_text_preview && item.full_text_preview.length
      ? item.full_text_preview
      : [item.excerpt || item.summary_uk || ''];
    textEl.innerHTML = paras.map((p) => `<p>${escapeHtml(p)}</p>`).join('');

    const srcLink = document.getElementById('drawer-source-link');
    srcLink.href = item.source_url || '#';

    drawerPrev.disabled = index <= 0;
    drawerNext.disabled = index >= allItems.length - 1;

    drawer.hidden = false;
    drawer.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';
    document.getElementById('drawer-body').scrollTop = 0;
    drawerClose.focus();
  }

  function closeDrawer() {
    if (!drawer || drawer.hidden) return;
    drawer.hidden = true;
    drawer.setAttribute('aria-hidden', 'true');
    document.body.style.overflow = '';
    if (lastTriggerEl && typeof lastTriggerEl.focus === 'function') {
      lastTriggerEl.focus();
    }
  }

  if (drawerClose) drawerClose.addEventListener('click', closeDrawer);
  if (drawer) {
    drawer.addEventListener('click', (e) => {
      if (e.target === drawer) closeDrawer();
    });
  }
  if (drawerPrev) {
    drawerPrev.addEventListener('click', () => {
      if (currentDrawerIndex > 0) openDrawer(currentDrawerIndex - 1, lastTriggerEl);
    });
  }
  if (drawerNext) {
    drawerNext.addEventListener('click', () => {
      if (currentDrawerIndex < allItems.length - 1) openDrawer(currentDrawerIndex + 1, lastTriggerEl);
    });
  }

  // Lightbox
  const lightbox = document.getElementById('lightbox');
  const lightboxImg = document.getElementById('lightbox-img');
  const lightboxCaption = document.getElementById('lightbox-caption');
  const lightboxClose = document.getElementById('lightbox-close');

  function openLightbox(src, caption) {
    if (!lightbox || !src) return;
    lightboxImg.src = src;
    lightboxImg.alt = caption || '';
    lightboxCaption.textContent = caption || '';
    lightbox.hidden = false;
    lightbox.setAttribute('aria-hidden', 'false');
    lightboxClose.focus();
  }

  function closeLightbox() {
    if (!lightbox || lightbox.hidden) return;
    lightbox.hidden = true;
    lightbox.setAttribute('aria-hidden', 'true');
    lightboxImg.src = '';
  }

  if (lightboxClose) lightboxClose.addEventListener('click', closeLightbox);
  if (lightbox) {
    lightbox.addEventListener('click', (e) => {
      if (e.target === lightbox) closeLightbox();
    });
  }

  // Global click delegation for dossier & lightbox
  document.addEventListener('click', (e) => {
    const dossierBtn = e.target.closest('[data-open-dossier]');
    if (dossierBtn) {
      const idx = Number(dossierBtn.dataset.openDossier);
      openDrawer(idx, dossierBtn);
      return;
    }

    const lbBtn = e.target.closest('[data-lightbox-src]');
    if (lbBtn) {
      openLightbox(lbBtn.dataset.lightboxSrc, lbBtn.dataset.lightboxCaption || '');
    }
  });

  // Keyboard shortcuts
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (lightbox && !lightbox.hidden) {
        closeLightbox();
      } else if (drawer && !drawer.hidden) {
        closeDrawer();
      }
      return;
    }
    if (drawer && !drawer.hidden && (!lightbox || lightbox.hidden)) {
      if (e.key === 'ArrowLeft' && currentDrawerIndex > 0) {
        openDrawer(currentDrawerIndex - 1, lastTriggerEl);
      } else if (e.key === 'ArrowRight' && currentDrawerIndex < allItems.length - 1) {
        openDrawer(currentDrawerIndex + 1, lastTriggerEl);
      }
    }
  });

  // Search input
  const searchInput = document.getElementById('chronicle-search');
  if (searchInput) {
    searchInput.addEventListener('input', (e) => {
      searchQuery = e.target.value;
      renderChronicle();
    });
  }

  // Load data & initialize
  async function init() {
    applyConfig();
    initReveals();

    try {
      const res = await fetch('./data/operations.json');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      allItems = Array.isArray(data.items) ? data.items : [];

      const totalEl = document.getElementById('stat-total');
      if (totalEl) animateCount(totalEl, data.total_items || allItems.length);

      const updatedEl = document.getElementById('stat-updated');
      if (updatedEl && data.updated_at) {
        updatedEl.textContent = String(data.updated_at).slice(0, 10);
      }

      renderKeyOperations();
      renderFilters();
      renderChronicle();
    } catch (err) {
      console.error('Failed to load operations.json:', err);
    }
  }

  init();
})();
