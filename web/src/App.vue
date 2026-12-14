<template>
  <v-app>
    <v-app-bar v-if="showShell" app color="#046307" elevation="0">
      <v-app-bar-nav-icon @click.stop="drawer = !drawer"></v-app-bar-nav-icon>
      <router-link :to="{ name: 'spendingInfoView' }" style="color: white">
        <v-toolbar-title>Our Finances</v-toolbar-title>
      </router-link>
      <v-spacer></v-spacer>
      <span v-if="displayName" class="text-white mr-2">
        {{ displayName }}<span v-if="role !== 'admin'" class="text-caption"> ({{ role }})</span>
      </span>
      <v-btn variant="text" color="white" icon="mdi-logout" aria-label="Sign out" @click="onLogout"></v-btn>
    </v-app-bar>

    <v-navigation-drawer
      v-if="showShell"
      v-model="drawer"
      :temporary="!isDesktop"
      :permanent="isDesktop"
      @update:model-value="onDrawerChange"
    >
      <v-list nav density="compact" color="#50C878">
        <v-list-item
          prepend-icon="mdi-invoice-arrow-right"
          title="Spending Info"
          :to="{ name: 'spendingInfoView' }"
          exact
          @click="onNavClick"
        ></v-list-item>
        <v-list-item
          prepend-icon="mdi-relation-one-to-only-one"
          title="Categorize Transactions"
          :to="{ name: 'catTransactions' }"
          @click="onNavClick"
        ></v-list-item>
        <v-list-item
          prepend-icon="mdi-bank-transfer"
          title="Big Money Transfers"
          :to="{ name: 'bigMoneyTransfers' }"
          @click="onNavClick"
        ></v-list-item>
        <v-list-item
          prepend-icon="mdi-piggy-bank"
          title="Net Worth"
          :to="{ name: 'netWorth' }"
          @click="onNavClick"
        ></v-list-item>
        <v-list-item
          prepend-icon="mdi-chart-arc"
          title="Budget"
          :to="{ name: 'budget' }"
          @click="onNavClick"
        ></v-list-item>
        <v-list-item
          prepend-icon="mdi-file-document-outline"
          title="Reports"
          :to="{ name: 'reports' }"
          @click="onNavClick"
        ></v-list-item>
      </v-list>

      <template #append>
        <div class="text-center text-caption text-medium-emphasis py-1">
          {{ version }}
        </div>
        <v-list nav density="compact" color="#50C878">
          <v-list-item
            prepend-icon="mdi-cog"
            title="Settings"
            :to="{ name: 'settings' }"
            @click="onNavClick"
          ></v-list-item>
        </v-list>
      </template>
    </v-navigation-drawer>

    <v-main>
      <router-view />
    </v-main>

    <v-snackbar v-model="notice.show" color="warning" :timeout="4000">
      {{ notice.text }}
    </v-snackbar>
  </v-app>
</template>

<script setup>
import { ref, onMounted, watch, computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useBreakpoints } from './composables/useBreakpoints';
import { useAuth } from './composables/useAuth';
import { onApiEvent } from './api/requests';
// The release this page was built for.
const version = import.meta.env.VITE_APP_VERSION || "dev";

const { isMobile, isDesktop } = useBreakpoints();
const { isLoggedIn, logout, displayName, role } = useAuth();
const notice = ref({ show: false, text: '' });
const route = useRoute();
const router = useRouter();
const drawer = ref(true);
const v = version;

// Hide the app bar + nav drawer on the login page and when logged out.
const showShell = computed(() => isLoggedIn.value && route.name !== 'login');

const onLogout = async () => {
  await logout();
  router.replace({ name: 'login' });
};

// Signed out elsewhere (expired, disabled, restore): back to sign-in.
onApiEvent('unauthorized', async () => {
  await logout({ local: true });
  if (route.name !== 'login') router.replace({ name: 'login', query: { redirect: route.fullPath } });
});
// The server is the authority on roles; say so when it refuses.
onApiEvent('forbidden', (detail) => {
  notice.value = { show: true, text: typeof detail === 'string' ? detail : 'Your role cannot do this.' };
});

// Initialize drawer state based on screen size
onMounted(() => {
  drawer.value = isDesktop.value;
});

// Watch for breakpoint changes and adjust drawer accordingly
watch(isDesktop, (newValue) => {
  drawer.value = newValue;
});

// Close drawer on mobile when navigating
const onNavClick = () => {
  if (!isDesktop.value) {
    drawer.value = false;
  }
};

// Handle drawer state changes
const onDrawerChange = (value) => {
  drawer.value = value;
};
</script>

<style>
/* Global mobile-friendly styles */

/* Ensure minimum touch target sizes on mobile */
@media (max-width: 599px) {
  /* Increase button sizes for better touch targets */
  .v-btn {
    min-height: 44px !important;
    min-width: 44px !important;
  }

  /* Increase list item height for better touch targets */
  .v-list-item {
    min-height: 48px !important;
  }

  /* Ensure input fields have adequate height */
  .v-field {
    min-height: 48px !important;
  }

  /* Improve tab touch targets */
  .v-tab {
    min-height: 48px !important;
    min-width: 80px !important;
  }

  /* Better spacing for cards on mobile */
  .v-card {
    margin-bottom: 12px !important;
  }

  /* Improve icon button touch targets */
  .v-btn--icon {
    min-width: 44px !important;
    min-height: 44px !important;
  }

  /* Ensure dialog close buttons are large enough */
  .v-dialog .v-btn--icon {
    width: 44px !important;
    height: 44px !important;
  }

  /* Improve checkbox and radio button touch areas */
  .v-checkbox,
  .v-radio {
    min-height: 44px !important;
  }

  /* Better padding for mobile containers */
  .v-container {
    padding: 12px !important;
  }

  /* Improve table cell padding on mobile for card views */
  .v-table .v-table__wrapper tbody td {
    padding: 12px 16px !important;
  }
}

/* Tablet adjustments */
@media (min-width: 600px) and (max-width: 959px) {
  .v-btn {
    min-height: 40px !important;
  }

  .v-list-item {
    min-height: 44px !important;
  }
}

/* Improve overall touch experience */
* {
  -webkit-tap-highlight-color: rgba(0, 0, 0, 0.1);
  touch-action: manipulation;
}

/* Smooth scrolling for better mobile experience */
html {
  scroll-behavior: smooth;
}

/* Prevent text selection on buttons and interactive elements */
button,
.v-btn,
.v-list-item {
  -webkit-user-select: none;
  -moz-user-select: none;
  -ms-user-select: none;
  user-select: none;
}
</style>
