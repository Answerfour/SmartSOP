<script setup>
import { storeToRefs } from 'pinia'
import { useAuthStore } from '@/stores/auth'
import LoginPage from '@/views/LoginPage.vue'
import DashboardView from '@/views/DashboardView.vue'

const auth = useAuthStore()
const { isLoggedIn } = storeToRefs(auth)
</script>

<template>
  <LoginPage v-if="!isLoggedIn" />
  <DashboardView v-else />
</template>
