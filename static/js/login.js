document.addEventListener('DOMContentLoaded', function () {
    // Get Firebase config from script tag
    const configElement = document.getElementById('firebase-config');
    if (!configElement) {
        console.error("Firebase config not found");
        return;
    }

    let firebaseConfig;
    try {
        firebaseConfig = JSON.parse(configElement.textContent);
    } catch (e) {
        console.error("Failed to parse Firebase config", e);
        return;
    }

    // Validate required DOM elements exist
    const loginForm = document.getElementById('loginForm');
    const messageBox = document.getElementById('loginMessage');

    if (!loginForm || !messageBox) {
        console.warn('Login form or message box not found. Skipping login.js initialization.');
        return;
    }

    const loginButton = loginForm.querySelector('button[type="submit"]');
    const emailInput = document.getElementById('email');
    const passwordInput = document.getElementById('password');

    // Exit if critical elements are missing
    if (!loginButton || !emailInput || !passwordInput) {
        console.warn('Required login elements not found. Skipping login.js initialization.');
        return;
    }

    firebase.initializeApp(firebaseConfig);

    // Check for session expiry flag
    if (sessionStorage.getItem('cms_session_expired') === 'true') {
        showMessage('Your session has expired. Please login again.', 'warning');
        sessionStorage.removeItem('cms_session_expired');
    }

    loginForm.addEventListener('submit', function (e) {
        e.preventDefault();
        const email = emailInput.value;
        const password = passwordInput.value;

        // Show loading state
        loginButton.disabled = true;
        loginButton.textContent = 'Signing in...';
        showMessage('Authenticating...', 'info');

        let currentUser = null;

        firebase.auth().signInWithEmailAndPassword(email, password)
            .then((userCredential) => {
                currentUser = userCredential.user;
                return currentUser.getIdToken();
            })
            .then((idToken) => {
                return fetch('/api/auth_login', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ idToken: idToken })
                })
                    .then(res => res.json())
                    .then(data => {
                        return { data, idToken };
                    });
            })
            .then(({ data, idToken }) => {
                if (data.success) {
                    localStorage.setItem('cms_token', idToken);
                    localStorage.setItem('cms_role', data.role);
                    localStorage.setItem('cms_email', currentUser.email);

                    showMessage('Login successful! Redirecting...', 'success');

                    setTimeout(() => {
                        if (data.first_login) {
                            window.location.href = '/force-change-password';
                        } else {
                            window.location.href = '/dashboard';
                        }
                    }, 500);
                } else {
                    resetButton();
                    showMessage(data.error, 'error');
                }
            })
            .catch((error) => {
                console.error(error);
                resetButton();

                let errorMessage = 'Login failed. Please try again.';
                if (error.code === 'auth/invalid-email') {
                    errorMessage = 'Invalid email address.';
                } else if (error.code === 'auth/user-disabled') {
                    errorMessage = 'This account has been disabled.';
                } else if (error.code === 'auth/user-not-found' || error.code === 'auth/wrong-password') {
                    errorMessage = 'Invalid email or password.';
                } else if (error.code === 'auth/too-many-requests') {
                    errorMessage = 'Too many failed attempts. Please try again later.';
                } else if (error.message) {
                    errorMessage = error.message;
                }

                showMessage(errorMessage, 'error');
            });
    });

    function resetButton() {
        if (loginButton) {
            loginButton.disabled = false;
            loginButton.textContent = 'Sign In';
        }
    }

    function showMessage(msg, type) {
        if (!messageBox) return;

        messageBox.textContent = msg;
        messageBox.classList.remove('hidden');

        // Use Tailwind classes for alerts
        if (type === 'error') {
            messageBox.className = 'mb-4 p-3 rounded text-sm bg-red-50 text-red-800 border border-red-200';
        } else if (type === 'success') {
            messageBox.className = 'mb-4 p-3 rounded text-sm bg-green-50 text-green-800 border border-green-200';
        } else {
            messageBox.className = 'mb-4 p-3 rounded text-sm bg-blue-50 text-blue-800 border border-blue-200';
        }
    }
});
