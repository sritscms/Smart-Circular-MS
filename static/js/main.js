// Modern High-End SaaS UI - Dashboard Logic
document.addEventListener('DOMContentLoaded', function () {
    const token = localStorage.getItem('cms_token');
    if (!token && window.location.pathname !== '/login') {
        window.location.href = '/login';
        return;
    }

    const container = document.getElementById('circularsContainer');
    const categoryFilter = document.getElementById('categoryFilter');

    if (container) {
        loadCategories();
        loadCirculars(token);

        if (categoryFilter) {
            categoryFilter.addEventListener('change', (e) => {
                loadCirculars(token, e.target.value);
            });
        }
    }
});

function loadCategories() {
    const select = document.getElementById('categoryFilter');
    if (!select) return;

    fetch('/api/categories')
        .then(r => r.json())
        .then(categories => {
            select.innerHTML = '<option value="all">All Categories</option>';

            categories.forEach(cat => {
                const option = document.createElement('option');
                option.value = cat;
                option.textContent = cat;
                select.appendChild(option);
            });
        })
        .catch(err => console.error('Error loading categories:', err));
}

function refreshCirculars() {
    const token = localStorage.getItem('cms_token');
    const categoryFilterEl = document.getElementById('categoryFilter');
    const btn = document.getElementById('refreshBtn');
    const icon = document.getElementById('refreshIcon');

    if (!btn || !categoryFilterEl) return;

    const categoryFilter = categoryFilterEl.value;

    btn.disabled = true;
    if (icon) {
        icon.style.display = 'inline-block';
        icon.style.animation = 'spin 0.6s linear infinite';
    }

    loadCirculars(token, categoryFilter).finally(() => {
        setTimeout(() => {
            btn.disabled = false;
            if (icon) icon.style.animation = '';
        }, 600);
    });
}

function isNewCircular(dateStr) {
    try {
        const circularDate = new Date(dateStr);
        const now = new Date();
        const diffTime = Math.abs(now - circularDate);
        const diffDays = Math.ceil(diffTime / (1000 * 60 * 60 * 24));
        return diffDays <= 7;
    } catch {
        return false;
    }
}

function showSkeletonLoaders() {
    const container = document.getElementById('circularsContainer');
    if (!container) return;

    container.innerHTML = '<div class="loading">Loading circulars...</div>';
}

function loadCirculars(token, categoryFilter = 'all') {
    const container = document.getElementById('circularsContainer');
    if (!container) return Promise.resolve();

    showSkeletonLoaders();

    return fetch('/api/circulars', {
        headers: { 'Authorization': 'Bearer ' + token }
    })
        .then(res => {
            if (res.status === 401) {
                sessionStorage.setItem('cms_session_expired', 'true');
                localStorage.clear();
                window.location.href = '/login';
                throw new Error("Unauthorized");
            }
            return res.json();
        })
        .then(data => {
            container.innerHTML = '';

            if (!data.circulars || data.circulars.length === 0) {
                container.innerHTML = '<div class="card p-16 text-center"><svg class="mx-auto h-16 w-16 empty-state-icon mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"></path></svg><p class="text-gray-900 text-lg font-medium mb-1">No circulars available</p><p class="text-gray-500 text-sm">No circulars match your department and year</p></div>';
                return;
            }

            const filtered = categoryFilter === 'all' ? data.circulars : data.circulars.filter(c => c.category === categoryFilter);

            if (filtered.length === 0) {
                container.innerHTML = '<div class="card p-16 text-center"><svg class="mx-auto h-16 w-16 empty-state-icon mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M3 4a1 1 0 011-1h16a1 1 0 011 1v2.586a1 1 0 01-.293.707l-6.414 6.414a1 1 0 00-.293.707V17l-4 4v-6.586a1 1 0 00-.293-.707L3.293 7.293A1 1 0 013 6.586V4z"></path></svg><p class="text-gray-900 text-lg font-medium mb-1">No circulars in "' + categoryFilter + '"</p><button onclick="document.getElementById(\'categoryFilter\').value=\'all\'; refreshCirculars();" class="btn btn-secondary mt-4">Clear Filter</button></div>';
                return;
            }

            const list = document.createElement('div');
            list.className = 'space-y-4';

            filtered.forEach(c => {
                const isNew = isNewCircular(c.date);
                const item = document.createElement('div');

                // Store new backend fields safely
                const circularId = c.id || '';
                const isViewed = c.is_viewed || false;
                const targetRoles = c.target_roles || [];

                // Card styling with conditional accent border and muted state
                const cardClasses = isViewed
                    ? 'card card-hover circular-card-viewed p-5'
                    : 'card card-hover circular-card-new p-5';

                item.className = cardClasses;

                // NEW/VIEWED badges with improved styling
                const viewBadge = isViewed
                    ? '<span class="badge badge-viewed" data-view-status="viewed">VIEWED</span>'
                    : '<span class="badge badge-new" data-view-status="new">NEW</span>';

                const deptInfo = c.target_dept !== 'All' ? '<span class="text-sm text-gray-500">' + c.target_dept + '</span>' : '';
                const yearInfo = c.target_year !== 'All' ? '<span class="text-sm text-gray-500">Year ' + c.target_year + '</span>' : '';
                const separator = deptInfo && yearInfo ? '<span class="text-gray-300 mx-2">•</span>' : '';

                item.innerHTML = '<div class="flex justify-between items-start gap-4 mb-3"><h3 class="text-lg font-semibold text-gray-900 flex-1 leading-snug">' + c.title + '</h3>' + viewBadge + '</div><div class="flex flex-wrap items-center gap-2 text-sm mb-4"><span class="badge badge-category">' + c.category + '</span>' + (deptInfo ? deptInfo : '') + (yearInfo ? separator + yearInfo : '') + '</div><div class="flex justify-between items-center pt-4 border-t border-gray-100"><span class="text-sm text-gray-400">' + c.date + '</span><a href="' + c.link + '" target="_blank" class="btn btn-primary text-sm view-circular-link" data-circular-id="' + circularId + '" data-is-viewed="' + isViewed + '">View Circular<svg class="ml-1.5 w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"></path></svg></a></div>';

                list.appendChild(item);
            });

            container.appendChild(list);

            // Attach click handlers for view tracking
            attachViewHandlers(token);
        })
        .catch(err => {
            console.error('Error loading circulars:', err);
            if (err.message !== 'Unauthorized') {
                container.innerHTML = '<div class="card p-16 text-center"><svg class="mx-auto h-16 w-16 text-red-300 mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg><p class="text-gray-900 text-lg font-medium mb-1">Unable to load circulars</p><p class="text-gray-500 text-sm mb-6">Please check your connection and try again</p><button onclick="refreshCirculars()" class="btn btn-primary">Retry</button></div>';
            }
        });
}

function logout() {
    localStorage.clear();
    window.location.href = '/login';
}

// Phase 8 Frontend Step 1: View tracking functions
function attachViewHandlers(token) {
    const viewLinks = document.querySelectorAll('.view-circular-link');
    if (!viewLinks) return;

    viewLinks.forEach(link => {
        link.addEventListener('click', function (e) {
            const circularId = this.getAttribute('data-circular-id');
            if (circularId) {
                // Phase 8 Frontend Step 2: Pass link element for UI updates
                markCircularAsViewed(token, circularId, this);
            }
        });
    });
}

function markCircularAsViewed(token, circularId, link) {
    if (!token || !circularId) return;

    // Check if already viewed
    const alreadyViewed = link.getAttribute('data-is-viewed') === 'true';
    if (alreadyViewed) {
        return; // Skip API call if already viewed
    }

    // Find the badge element - look in parent card
    const circularCard = link.closest('.card');
    if (!circularCard) return;

    const badge = circularCard.querySelector('[data-view-status]');
    if (!badge) return;

    // Store original state for rollback
    const originalBadgeText = badge.textContent;
    const originalBadgeClass = badge.className;
    const originalCardClass = circularCard.className;

    // Optimistic update
    badge.textContent = 'VIEWED';
    badge.className = 'badge badge-viewed';
    badge.setAttribute('data-view-status', 'viewed');
    link.setAttribute('data-is-viewed', 'true');
    link.style.pointerEvents = 'none'; // Disable to prevent double clicks

    // Update card styling to muted state
    circularCard.className = 'card card-hover circular-card-viewed p-5';

    fetch('/api/circular/view', {
        method: 'POST',
        headers: {
            'Authorization': 'Bearer ' + token,
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({ circular_id: circularId })
    })
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                console.log('Circular marked as viewed:', circularId);
                // Keep the optimistic update
            } else {
                // Rollback on failure
                badge.textContent = originalBadgeText;
                badge.className = originalBadgeClass;
                badge.setAttribute('data-view-status', 'new');
                link.setAttribute('data-is-viewed', 'false');
                link.style.pointerEvents = 'auto';
                circularCard.className = originalCardClass;
                console.error('Failed to mark as viewed:', data.message);
            }
        })
        .catch(err => {
            // Rollback on error
            badge.textContent = originalBadgeText;
            badge.className = originalBadgeClass;
            badge.setAttribute('data-view-status', 'new');
            link.setAttribute('data-is-viewed', 'false');
            link.style.pointerEvents = 'auto';
            circularCard.className = originalCardClass;
            console.error('Error marking circular as viewed:', err);
        });
}

const style = document.createElement('style');
style.textContent = '@keyframes spin { to { transform: rotate(360deg); } }';
document.head.appendChild(style);

function showToast(message, type = 'success') {
    const toast = document.createElement('div');
    toast.className = 'toast fixed top-6 right-6 z-50 px-6 py-4 rounded-xl shadow-2xl flex items-center gap-3 ' + (type === 'success' ? 'bg-green-600' : 'bg-red-600') + ' text-white font-medium';

    const iconPath = type === 'success' ? 'M5 13l4 4L19 7' : 'M6 18L18 6M6 6l12 12';
    toast.innerHTML = '<svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="' + iconPath + '"></path></svg><span>' + message + '</span>';

    document.body.appendChild(toast);

    setTimeout(() => {
        toast.classList.add('hiding');
        setTimeout(() => toast.remove(), 400);
    }, 3000);
}

window.showToast = showToast;
