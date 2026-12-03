import { ref, computed } from "vue";
import ApiRequests from "@/api/requests";

// Who is signed in, as the API says (GET /auth/me). The session itself is an
// HttpOnly cookie, so nothing about it is kept in browser storage.
const user = ref(null);
const checked = ref(false);

const RANK = { viewer: 0, member: 1, admin: 2 };

const isLoggedIn = computed(() => !!user.value);
const username = computed(() => user.value?.username || null);
const displayName = computed(() => user.value?.display_name || user.value?.username || null);
const role = computed(() => user.value?.role || null);
const isAdmin = computed(() => role.value === "admin");
// Members and admins record and edit; viewers only read.
const canEdit = computed(() => (RANK[role.value] ?? -1) >= RANK.member);

async function loadMe() {
  try {
    const { data } = await ApiRequests.getMe();
    user.value = data;
  } catch {
    user.value = null;
  } finally {
    checked.value = true;
  }
  return user.value;
}

async function ensureChecked() {
  if (!checked.value) await loadMe();
  return user.value;
}

function clearSession() {
  user.value = null;
  checked.value = true;
}

export function useAuth() {
  async function login(name, password) {
    const { data } = await ApiRequests.login({ username: name, password });
    user.value = data;
    checked.value = true;
    return data;
  }

  async function logout({ local = false } = {}) {
    if (!local) {
      try {
        await ApiRequests.logout();
      } catch {
        /* already signed out */
      }
    }
    clearSession();
  }

  return { user, username, displayName, role, isLoggedIn, isAdmin, canEdit, login, logout, loadMe };
}

export { user, username, role, isLoggedIn, isAdmin, canEdit, clearSession, ensureChecked };
