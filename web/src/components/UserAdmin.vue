<template>
  <v-container fluid>
    <v-row>
      <v-col cols="12" md="5">
        <v-card variant="outlined">
          <v-card-title class="text-h6">
            <v-icon start>mdi-account-plus</v-icon>
            Add someone
          </v-card-title>
          <v-card-subtitle>
            Give them the temporary password; they change it under Account.
          </v-card-subtitle>
          <v-card-text>
            <v-text-field v-model="draft.username" label="Username" variant="outlined" density="compact" class="mb-2"
              autocomplete="off"></v-text-field>
            <v-text-field v-model="draft.display_name" label="Display name" variant="outlined" density="compact"
              class="mb-2"></v-text-field>
            <v-select v-model="draft.role" :items="roleOptions" label="Role" variant="outlined" density="compact"
              class="mb-2"></v-select>
            <v-text-field v-model="draft.password" label="Temporary password (10+ characters)" type="password"
              autocomplete="new-password" variant="outlined" density="compact"></v-text-field>
          </v-card-text>
          <v-card-actions>
            <v-spacer></v-spacer>
            <v-btn color="primary" variant="flat" :loading="creating" @click="create">Add</v-btn>
          </v-card-actions>
        </v-card>

        <v-card variant="outlined" class="mt-4">
          <v-card-text class="text-body-2">
            <div><strong>Viewer</strong>: sees everything, changes nothing.</div>
            <div><strong>Member</strong>: also categorizes, uploads statements, edits budgets and balances.</div>
            <div><strong>Admin</strong>: also users, AI settings, backups and restore.</div>
          </v-card-text>
        </v-card>
      </v-col>

      <v-col cols="12" md="7">
        <v-card variant="outlined">
          <v-card-title class="text-h6">
            <v-icon start>mdi-account-group</v-icon>
            People
          </v-card-title>
          <v-card-text>
            <v-table density="compact">
              <thead>
                <tr>
                  <th class="text-left">User</th>
                  <th class="text-left">Role</th>
                  <th class="text-left">Active</th>
                  <th class="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="u in users" :key="u.id">
                  <td>
                    {{ u.display_name }}
                    <div class="text-caption text-medium-emphasis">
                      {{ u.username }}<span v-if="u.id === me?.id"> (you)</span>
                      <span v-if="!u.has_password"> · no password yet</span>
                    </div>
                  </td>
                  <td style="min-width: 130px">
                    <v-select :model-value="u.role" :items="roleOptions" density="compact" variant="plain"
                      hide-details :disabled="busy === u.id" @update:model-value="(r) => update(u, { role: r })"></v-select>
                  </td>
                  <td>
                    <v-switch :model-value="u.is_active" density="compact" hide-details color="primary"
                      :disabled="busy === u.id || u.id === me?.id"
                      @update:model-value="(v) => update(u, { is_active: v })"></v-switch>
                  </td>
                  <td class="text-right text-no-wrap">
                    <v-btn icon="mdi-lock-reset" size="small" variant="text" title="Set a new password"
                      @click="openReset(u)"></v-btn>
                    <v-btn icon="mdi-delete" size="small" variant="text" color="error" title="Remove"
                      :disabled="u.id === me?.id" @click="remove(u)"></v-btn>
                  </td>
                </tr>
              </tbody>
            </v-table>
          </v-card-text>
        </v-card>

        <v-card variant="outlined" class="mt-4">
          <v-card-title class="text-h6">
            <v-icon start>mdi-history</v-icon>
            Recent activity
          </v-card-title>
          <v-card-text>
            <v-table density="compact">
              <tbody>
                <tr v-for="e in events" :key="e.id">
                  <td class="text-no-wrap">{{ new Date(e.at).toLocaleString() }}</td>
                  <td>{{ e.actor || "—" }}</td>
                  <td>
                    <span :class="{ 'text-error': !e.success }">{{ e.action }}</span>
                  </td>
                </tr>
              </tbody>
            </v-table>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>

    <v-dialog v-model="reset.show" max-width="420">
      <v-card>
        <v-card-title>New password for {{ reset.user?.display_name }}</v-card-title>
        <v-card-text>
          <v-text-field v-model="reset.password" label="New password (10+ characters)" type="password"
            autocomplete="new-password" variant="outlined" density="compact"></v-text-field>
          <div class="text-caption">Their sessions end; they sign in with this password.</div>
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn variant="text" @click="reset.show = false">Cancel</v-btn>
          <v-btn color="primary" variant="flat" @click="doReset">Set</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <v-snackbar v-model="snack.show" :color="snack.color" :timeout="3500">{{ snack.text }}</v-snackbar>
  </v-container>
</template>

<script>
import ApiRequests from "@/api/requests";
import { useAuth } from "@/composables/useAuth";

const detail = (e, fallback) => {
  const d = e?.response?.data?.detail;
  return typeof d === "string" ? d : fallback;
};

export default {
  name: "UserAdmin",
  setup() {
    const { user } = useAuth();
    return { me: user };
  },
  data() {
    return {
      users: [],
      events: [],
      busy: null,
      creating: false,
      draft: { username: "", display_name: "", role: "viewer", password: "" },
      reset: { show: false, user: null, password: "" },
      snack: { show: false, text: "", color: "success" },
      roleOptions: [
        { title: "Viewer", value: "viewer" },
        { title: "Member", value: "member" },
        { title: "Admin", value: "admin" },
      ],
    };
  },
  created() {
    this.load();
  },
  methods: {
    notify(text, color = "success") {
      this.snack = { show: true, text, color };
    },
    async load() {
      try {
        this.users = (await ApiRequests.getUsers()).data.users;
        this.events = (await ApiRequests.getAuditLog(25)).data.events;
      } catch (e) {
        this.notify(detail(e, "Failed to load users"), "error");
      }
    },
    async create() {
      this.creating = true;
      try {
        await ApiRequests.createUser(this.draft);
        this.notify(`Added ${this.draft.username}`);
        this.draft = { username: "", display_name: "", role: "viewer", password: "" };
        await this.load();
      } catch (e) {
        this.notify(detail(e, "Could not add the user"), "error");
      } finally {
        this.creating = false;
      }
    },
    async update(u, change) {
      this.busy = u.id;
      try {
        await ApiRequests.updateUser(u.id, change);
        this.notify("Saved");
      } catch (e) {
        this.notify(detail(e, "Could not save"), "error");
      } finally {
        this.busy = null;
        await this.load();
      }
    },
    openReset(u) {
      this.reset = { show: true, user: u, password: "" };
    },
    async doReset() {
      try {
        await ApiRequests.resetUserPassword(this.reset.user.id, this.reset.password);
        this.notify("Password set");
        this.reset.show = false;
        await this.load();
      } catch (e) {
        this.notify(detail(e, "Could not set the password"), "error");
      }
    },
    async remove(u) {
      if (!window.confirm(`Remove ${u.display_name}? This cannot be undone.`)) return;
      try {
        await ApiRequests.deleteUser(u.id);
        this.notify(`Removed ${u.display_name}`);
        await this.load();
      } catch (e) {
        this.notify(detail(e, "Could not remove the user"), "error");
      }
    },
  },
};
</script>
