<script setup lang="ts">
import { withBase } from 'vitepress'

const guides = [
  { path: '/partner-api.html', title: 'Партнерський API', summary: 'Вбудуйте віджет, передавайте та скасовуйте замовлення.' },
  { path: '/browser-demo.html', title: 'Демо в браузері', summary: 'Пройдіть шлях від книгарні до кабінету.' },
  { path: '/cabinet-api.html', title: 'Кабінет', summary: 'Вхід, черга замовлень і виміри коробок.' },
  { path: '/batches-api.html', title: 'Партії та передача', summary: 'Плани доставки, накладні й передача перевізнику.' },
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
