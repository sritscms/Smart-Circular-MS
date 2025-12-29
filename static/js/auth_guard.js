// Phase 6: Enhanced auth guard with stability improvements
(function () {
    // ================================
    // PUBLIC PAGE BYPASS (CRITICAL FIX)
    // ================================
    const PUBLIC_PATHS = ['/login', '/change-password', '/force-change-password'];

    if (PUBLIC_PATHS.includes(window.location.pathname)) {
        console.log('[AuthGuard] Public page detected, skipping auth check');
        return;
    }

    // Prevent duplicate executions
    if (window._authGuardExecuted) return;
    window._authGuardExecuted = true;

    const token = localStorage.getItem('cms_token');
    const currentPath = window.location.pathname;

    // 1. Basic Token Check
    if (!token) {
        console.warn("No token found. Redirecting to login.");
        localStorage.clear();
        window.location.href = '/login';
        return;
    }

    // 2. Verify Identity with Backend (Single Source of Truth)
    fetch('/api/me', {
        headers: {
            'Authorization': 'Bearer ' + token
        }
    })
        .then(res => {
            if (res.status === 401 || res.status === 403) {
                // Token expired or invalid - clean logout
                localStorage.clear();
                sessionStorage.clear();

                // Phase 6: User-friendly session expiry message
                if (res.status === 401) {
                    sessionStorage.setItem('_sessionExpired', 'true');
                }

                window.location.href = '/login';
                throw new Error("Session Invalid");
            }
            return res.json();
        })
        .then(user => {
            // --- RULE 1: First Login Enforcement ---
            if (user.first_login === true) {
                // User MUST change password.
                if (currentPath !== '/force-change-password') {
                    console.warn("First login detected. Forcing password change.");
                    window.location.href = '/force-change-password';
                }
            }
            else {
                // User has ALREADY changed password.
                // If they try to go back to the change-password page, kick them to dashboard.
                if (currentPath === '/force-change-password') {
                    window.location.href = '/dashboard';
                }
            }

            // --- RULE 2: Cache User Info (Optional, for UI display only) ---
            localStorage.setItem('cms_role', user.role);
            localStorage.setItem('cms_email', user.email);

            // --- RULE 3: Show admin menu items if user is Admin ---
            if (user.role === 'Admin') {
                document.querySelectorAll('.admin-only').forEach(el => {
                    el.classList.remove('hidden');
                });
            }
        })
        .catch(err => {
            console.error("Auth Guard Check Failed:", err);
            // Already redirected if 401/403, this is for network errors
        });
})();

// Execute on DOMContentLoaded
document.addEventListener('DOMContentLoaded', function () {
    // Auth guard already executed in IIFE above
});
