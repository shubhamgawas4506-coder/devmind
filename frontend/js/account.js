import {accountAPI} from "./core/account-api.js";

const $ = id => document.getElementById(id);

let registering = false;

try {
    const theme = localStorage.getItem("devmind-account-theme");
    if (theme === "light" || theme === "dark") {
        document.documentElement.dataset.theme = theme;
    }
} catch {}

$("dm-theme").addEventListener("click", () => {
    const theme = document.documentElement.dataset.theme === "dark"
        ? "light" : "dark";

    document.documentElement.dataset.theme = theme;

    try {
        localStorage.setItem("devmind-account-theme", theme);
    } catch {}
});

function setMode(value) {
    registering = value;
    $("dm-auth-title").textContent = value
        ? "Create your account." : "Welcome back.";
    $("dm-auth-description").textContent = value
        ? "Start building your engineering workspace."
        : "Sign in to your DevMind account.";

    $("dm-name-label").hidden = !value;
    $("dm-name").required = value;
    $("dm-password-hint").hidden = !value;
    $("dm-password").minLength = value ? 12 : 1;
    $("dm-password").autocomplete = value
        ? "new-password" : "current-password";

    $("dm-auth-submit").textContent = value
        ? "Create account" : "Sign in";
    $("dm-switch-label").textContent = value
        ? "Already have an account?" : "New to DevMind?";
    $("dm-switch").textContent = value
        ? "Sign in" : "Create an account";

    $("dm-auth-error").hidden = true;
    $("dm-auth-success").hidden = true;
}

$("dm-switch").addEventListener("click", () => {
    setMode(!registering);
});

$("dm-show-password").addEventListener("click", () => {
    const password = $("dm-password");
    const visible = password.type === "password";

    password.type = visible ? "text" : "password";
    $("dm-show-password").textContent = visible ? "Hide" : "Show";
    $("dm-show-password").setAttribute(
        "aria-label", visible ? "Hide password" : "Show password"
    );
});

$("dm-auth-form").addEventListener("submit", async event => {
    event.preventDefault();

    const submit = $("dm-auth-submit");
    submit.disabled = true;
    $("dm-switch").disabled = true;
    submit.textContent = "Please wait...";
    $("dm-auth-error").hidden = true;
    $("dm-auth-success").hidden = true;

    const payload = {
        email: $("dm-email").value.trim(),
        password: $("dm-password").value
    };

    try {
        if (registering) {
            payload.display_name = $("dm-name").value.trim();
            await accountAPI.register(payload);

            try {
                await accountAPI.logout();
            } catch {
                $("dm-password").value = "";
                setMode(false);
                throw new Error(
                    "Account created, but session cleanup failed. "
                    + "Please sign in again."
                );
            }

            $("dm-password").value = "";
            setMode(false);

            $("dm-auth-success").textContent =
                "Account created successfully. Please sign in to continue.";

            $("dm-auth-success").hidden = false;
            $("dm-password").focus();
            return;
        } else {
            await accountAPI.login(payload);
        }

        $("dm-password").value = "";
        location.replace("/workspace");
    } catch (error) {
        $("dm-auth-error").textContent = error.message;
        $("dm-auth-error").hidden = false;
    } finally {
        submit.disabled = false;
        $("dm-switch").disabled = false;
        submit.textContent = registering ? "Create account" : "Sign in";
    }
});

setMode(new URLSearchParams(location.search).get("mode") === "register");
