<template>
  <v-container class="fill-height" fluid>
    <v-row justify="center" align="center">
      <v-col cols="12" sm="8" md="5" lg="4">
        <v-card class="pa-2" elevation="4">
          <v-card-title class="d-flex align-center justify-center text-h5 py-4">
            <v-icon start color="#046307">mdi-finance</v-icon>
            Our Finances
          </v-card-title>

          <v-divider></v-divider>

          <v-card-text>
            <v-alert v-if="demoAccounts.length" type="info" variant="tonal" density="compact" class="mb-4">
              <div class="font-weight-medium mb-1">Demo: generated data, reset nightly.</div>
              <div v-for="a in demoAccounts" :key="a.username" class="text-body-2">
                <a href="#" @click.prevent="useDemo(a)">{{ a.username }}</a> ({{ a.role }})
                <span v-if="a.password"> / {{ a.password }}</span>
              </div>
            </v-alert>

            <v-form @submit.prevent="submit">
              <v-text-field
                v-model="form.username"
                label="Username"
                variant="outlined"
                density="compact"
                autocomplete="username"
                prepend-inner-icon="mdi-account"
                :disabled="submitting"
              ></v-text-field>

              <v-text-field
                v-model="form.password"
                label="Password"
                type="password"
                variant="outlined"
                density="compact"
                autocomplete="current-password"
                prepend-inner-icon="mdi-lock"
                :disabled="submitting"
              ></v-text-field>

              <v-alert v-if="error" type="error" density="compact" variant="tonal" class="mb-3">
                {{ error }}
              </v-alert>

              <v-btn type="submit" block color="#046307" :loading="submitting" class="mt-2">
                Sign in
              </v-btn>
            </v-form>

            <div class="text-caption text-medium-emphasis text-center mt-4">
              Accounts are created by an admin.
            </div>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>
  </v-container>
</template>

<script>
import ApiRequests from "@/api/requests";
import { useAuth } from "@/composables/useAuth";

export default {
  name: "Login",
  setup() {
    const { login } = useAuth();
    return { login };
  },
  data() {
    return {
      form: { username: "", password: "" },
      submitting: false,
      error: "",
      demoAccounts: [],
    };
  },
  async created() {
    try {
      const { data } = await ApiRequests.getAuthStatus();
      this.demoAccounts = data.demo_accounts || [];
    } catch {
      this.demoAccounts = [];
    }
  },
  methods: {
    useDemo(account) {
      this.form.username = account.username;
      this.form.password = account.password || "";
    },
    async submit() {
      this.error = "";
      if (!this.form.username || !this.form.password) {
        this.error = "Enter your username and password.";
        return;
      }
      this.submitting = true;
      try {
        await this.login(this.form.username.trim(), this.form.password);
        const redirect = typeof this.$route.query.redirect === "string" ? this.$route.query.redirect : "/";
        // Only same-app paths: never an absolute URL from the query string.
        this.$router.replace(redirect.startsWith("/") && !redirect.startsWith("//") ? redirect : "/");
      } catch (e) {
        const status = e?.response?.status;
        this.error =
          status === 429
            ? "Too many attempts. Wait a few minutes and try again."
            : e?.response?.data?.detail && typeof e.response.data.detail === "string"
              ? e.response.data.detail
              : "Sign-in failed.";
      } finally {
        this.submitting = false;
      }
    },
  },
};
</script>
