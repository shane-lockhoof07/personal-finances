<template>
  <v-app>
    <v-app-bar v-if="showShell" app color="#046307" elevation="0">
      <v-app-bar-nav-icon @click.stop="drawer = !drawer"></v-app-bar-nav-icon>
      <router-link :to="{ name: 'spendingInfoView' }" style="color: white">
        <v-toolbar-title>Our Finances</v-toolbar-title>
      </router-link>
      <v-spacer></v-spacer>
      <span v-if="displayName && !isMobile" class="text-white mr-2 text-no-wrap">
        {{ displayName }}<span v-if="role !== 'admin'" class="text-caption"> ({{ role }})</span>
      </span>
      <v-btn variant="text" color="white" icon="mdi-logout" aria-label="Sign out" @click="onLogout"></v-btn>
    </v-app-bar>

    <v-navigation-drawer
      v-if="showShell"
      v-model="drawer"
      :temporary="!isWide"
      :permanent="isWide"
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
      <!-- The wrapper gives the transition one element to move: several
           pages have more than one root (a tab bar and its window). -->
      <router-view v-slot="{ Component, route: viewRoute }">
        <transition name="page" mode="out-in">
          <div :key="viewRoute.name">
            <component :is="Component" />
          </div>
        </transition>
      </router-view>
    </v-main>

    <v-snackbar v-model="notice.show" color="warning" :timeout="4000">
      {{ notice.text }}
    </v-snackbar>
  </v-app>
</template>

<script setup>
import { ref, watch, computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useBreakpoints } from './composables/useBreakpoints';
import { useAuth } from './composables/useAuth';
import { onApiEvent } from './api/requests';
// The release this page was built for.
const version = import.meta.env.VITE_APP_VERSION || "dev";

// The drawer sits beside the page from 1280px; narrower windows (a
// half-screen window, a small laptop, a phone) get the whole width for the
// page and open the drawer over it.
const { isMobile, isWide } = useBreakpoints();
const { isLoggedIn, logout, displayName, role } = useAuth();
const notice = ref({ show: false, text: '' });
const route = useRoute();
const router = useRouter();
// Set before the first render, so the page does not lay out (and size its
// charts) without the drawer and then shift when it opens.
const drawer = ref(isWide.value);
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

// Open or close the drawer as the window crosses the breakpoint.
watch(isWide, (newValue) => {
  drawer.value = newValue;
});

// Close drawer on mobile when navigating
const onNavClick = () => {
  if (!isWide.value) {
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

  /* ...but a full-width (block) button still fills its column: the rule
     above outranked Vuetify's own min-width: 100%. */
  .v-btn.v-btn--block {
    min-width: 100% !important;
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

  /* Stacked full-width columns (each form field on its own row) keep
     Vuetify's 24px desktop gutter otherwise, which spreads a five-field form
     over two screens. */
  .v-row > [class*="v-col"] {
    padding-top: 6px;
    padding-bottom: 6px;
  }

  /* Better padding for mobile containers */
  .v-container {
    padding: 12px !important;
  }

  /* A container inside another (several tabs nest them) would double the
     side gutter: ~40px a side around a chart on a 393px iPhone. */
  .v-container .v-container {
    padding-left: 0 !important;
    padding-right: 0 !important;
  }

  .v-card-text {
    padding-left: 12px;
    padding-right: 12px;
  }

  /* Compact tables: Vuetify's 16px side padding and 14px+ text made most
     tables wider than a phone, so they scrolled sideways. */
  .v-table .v-table__wrapper > table > tbody > tr > td,
  .v-table .v-table__wrapper > table > thead > tr > th,
  .v-table .v-table__wrapper > table > tfoot > tr > td {
    padding: 6px 8px !important;
    font-size: 0.8125rem;
    height: auto !important;
    min-height: 36px;
  }

  /* Smaller headings and titles, so they fit on one or two lines. */
  .v-card-title {
    font-size: 1.05rem !important;
    padding: 10px 12px !important;
  }
  h1, .text-h4 {
    font-size: 1.5rem !important;
    line-height: 1.25 !important;
  }
  h2, .text-h5 {
    font-size: 1.2rem !important;
    line-height: 1.3 !important;
  }
  h3, .text-h6 {
    font-size: 1.05rem !important;
    line-height: 1.35 !important;
  }

  /* Buttons and tabs: Vuetify's wide uppercase letter-spacing made labels
     wrap or push neighbours onto a new row. */
  .v-btn {
    letter-spacing: 0.02em !important;
    padding-left: 12px;
    padding-right: 12px;
  }
  .v-tab {
    letter-spacing: 0.02em !important;
    font-size: 0.8125rem !important;
    padding-left: 10px !important;
    padding-right: 10px !important;
  }

  /* Field labels and hints a little smaller (the input text itself stays
     16px: iOS zooms the page into any smaller field when it is tapped). */
  .v-field-label {
    font-size: 0.875rem;
  }
  .v-messages {
    font-size: 0.7rem;
  }
}

/* Phones and narrow windows: card titles wrap instead of being cut off
   (Vuetify keeps them on one line, which clips long titles and pushes the
   title's action buttons out of the card). */
@media (max-width: 959px) {
  .v-card-title {
    white-space: normal;
    overflow-wrap: anywhere;
    line-height: 1.3;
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
  /* iOS Safari enlarges text when a phone turns to landscape; keep the
     layout's own sizes. */
  -webkit-text-size-adjust: 100%;
  text-size-adjust: 100%;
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
