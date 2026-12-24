<template>
  <Page :api="api" :initial-config="initialConfig" :app-page="true" :show_switch="false" />
</template>

<script setup>
import Page from './Page.vue'

defineProps({
  api: { type: [Object, Function], required: true },
  initialConfig: { type: Object, default: () => ({}) },
})
</script>
