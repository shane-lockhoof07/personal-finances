<!-- Your own phone notifications through ntfy: once a day, at the hour you
     choose, "N new transactions to categorize" when any arrived. -->
<template>
  <v-card variant="outlined">
    <v-card-title class="text-h6">
      <v-icon start>mdi-bell-outline</v-icon>
      Phone notifications
    </v-card-title>
    <v-card-text v-if="state">
      <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mb-3">{{ error }}</v-alert>

      <template v-if="topic">
        <v-alert type="success" variant="tonal" class="mb-3">
          In the <a href="https://ntfy.sh" target="_blank" rel="noopener noreferrer">ntfy app</a> on your phone,
          subscribe to this topic on <strong>{{ state.server }}</strong>:
          <pre class="topic my-2">{{ topic }}</pre>
          It is shown only now. Whoever knows it can read your notifications.
        </v-alert>
        <div class="d-flex ga-2 mb-3">
          <v-btn size="small" variant="tonal" prepend-icon="mdi-content-copy" @click="copy">Copy</v-btn>
          <v-btn size="small" variant="tonal" prepend-icon="mdi-send" :loading="busy === 'test'" @click="test">
            Send a test
          </v-btn>
          <v-btn size="small" variant="text" @click="topic = ''">Done</v-btn>
        </div>
      </template>

      <p class="mb-3">
        Once a day, a notification when new transactions are waiting to be categorized. It only says how
        many: never vendors or amounts.
      </p>

      <p v-if="!state.available" class="text-medium-emphasis">
        Not available here: the server has no master key (FIN_MASTER_KEYS) to keep the topic safe, or this is the
        demo.
      </p>

      <template v-else>
        <v-select
          v-model="hour"
          :items="hourOptions"
          label="Check at"
          :hint="`In ${state.timezone}. Sent only if something new arrived since the last one.`"
          persistent-hint
          variant="outlined"
          density="compact"
          class="mb-4"
          style="max-width: 260px"
          @update:model-value="saveHour"
        ></v-select>

        <div v-if="state.enabled" class="d-flex flex-wrap ga-2">
          <v-chip color="success" variant="tonal" prepend-icon="mdi-check">On</v-chip>
          <v-btn v-if="!topic" variant="tonal" prepend-icon="mdi-send" :loading="busy === 'test'" @click="test">
            Send a test
          </v-btn>
          <v-btn variant="text" prepend-icon="mdi-refresh" :loading="busy === 'on'" @click="turnOn">New topic</v-btn>
          <v-btn variant="text" color="error" :loading="busy === 'off'" @click="turnOff">Turn off</v-btn>
        </div>
        <v-btn v-else color="primary" variant="flat" prepend-icon="mdi-bell-ring" :loading="busy === 'on'" @click="turnOn">
          Turn on
        </v-btn>
        <p v-if="state.last_sent_at" class="text-caption text-medium-emphasis mt-3">
          Last sent {{ new Date(state.last_sent_at).toLocaleString() }}.
        </p>
      </template>
    </v-card-text>
    <v-snackbar v-model="snack.show" :color="snack.color" timeout="3000">{{ snack.text }}</v-snackbar>
  </v-card>
</template>

<script>
import ApiRequests from "@/api/requests";

export default {
  name: "NotificationSettings",
  data() {
    return {
      state: null,
      hour: 8,
      topic: "",
      busy: "",
      error: "",
      snack: { show: false, text: "", color: "success" },
      hourOptions: Array.from({ length: 24 }, (_, h) => ({
        title: `${String(h).padStart(2, "0")}:00`,
        value: h,
      })),
    };
  },
  async created() {
    try {
      this.apply((await ApiRequests.getNotifications()).data);
    } catch (e) {
      this.error = this.detail(e);
    }
  },
  methods: {
    apply(data) {
      this.state = data;
      this.hour = data.hour;
    },
    detail(e) {
      const d = e?.response?.data?.detail;
      return typeof d === "string" ? d : "Something went wrong";
    },
    async run(name, fn) {
      this.busy = name;
      this.error = "";
      try {
        await fn();
      } catch (e) {
        this.error = this.detail(e);
      } finally {
        this.busy = "";
      }
    },
    turnOn() {
      if (this.state.enabled && !confirm("Make a new topic? The one your phone subscribes to stops working.")) return;
      return this.run("on", async () => {
        const { data } = await ApiRequests.turnOnNotifications(this.hour);
        this.topic = data.topic;
        this.apply(data);
      });
    },
    turnOff() {
      return this.run("off", async () => {
        this.apply((await ApiRequests.turnOffNotifications()).data);
        this.topic = "";
      });
    },
    saveHour() {
      if (!this.state.enabled) return;
      return this.run("hour", async () => {
        this.apply((await ApiRequests.setNotificationHour(this.hour)).data);
        this.snack = { show: true, text: "Saved", color: "success" };
      });
    },
    test() {
      return this.run("test", async () => {
        await ApiRequests.testNotification();
        this.snack = { show: true, text: "Sent: check your phone", color: "success" };
      });
    },
    async copy() {
      try {
        await navigator.clipboard.writeText(this.topic);
        this.snack = { show: true, text: "Copied", color: "success" };
      } catch {
        this.snack = { show: true, text: "Couldn't copy: select it instead", color: "warning" };
      }
    },
  },
};
</script>

<style scoped>
.topic {
  font-size: 1.05rem;
  user-select: all;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
