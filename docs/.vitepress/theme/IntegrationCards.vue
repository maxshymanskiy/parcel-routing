<script setup lang="ts">
import { withBase } from 'vitepress'

const guides = [
  { path: '/partner-api.html', title: 'Partner API', summary: 'Embed the widget and send purchases and cancellations.' },
  { path: '/browser-demo.html', title: 'Browser demo', summary: 'Follow checkout with the sample bookstore and the cabinet.' },
  { path: '/cabinet-api.html', title: 'Cabinet API', summary: 'Sign in, review orders and record parcel measurements.' },
  { path: '/batches-api.html', title: 'Batches and handover', summary: 'Group orders, inspect plans and record carrier handover.' },
]
</script>

<template>
  <div class="guide-grid">
    <a v-for="guide in guides" :key="guide.path" class="guide-card" :href="withBase(guide.path)">
      <strong>{{ guide.title }} <span aria-hidden="true">↗</span></strong>
      <span>{{ guide.summary }}</span>
    </a>
  </div>
</template>
