import { defineConfig } from 'vitepress'

export default defineConfig({
  lang: 'en',
  title: 'Parcel Routing',
  description: 'Documentation for integrating Parcel Routing and preparing orders.',
  base: '/docs/',
  srcExclude: ['**/!(index|partner-api|browser-demo|cabinet-api|batches-api).md'],
  themeConfig: {
    nav: [{ text: 'Документація', link: '/' }],
    sidebar: [
      {
        text: 'Початок роботи',
        items: [
          { text: 'Огляд', link: '/' },
          { text: 'Демо в браузері', link: '/browser-demo' },
          { text: 'Партнерський API', link: '/partner-api' },
        ],
      },
      {
        text: 'Кабінет',
        items: [
          { text: 'Вхід і підготовка замовлень', link: '/cabinet-api' },
          { text: 'Партії та передача перевізнику', link: '/batches-api' },
        ],
      },
    ],
    outline: { label: 'На цій сторінці' },
    docFooter: { prev: 'Попередня сторінка', next: 'Наступна сторінка' },
    sidebarMenuLabel: 'Меню',
    returnToTopLabel: 'До початку сторінки',
    search: {
      provider: 'local',
      options: {
        translations: {
          button: { buttonText: 'Пошук', buttonAriaLabel: 'Пошук у документації' },
          modal: {
            displayDetails: 'Показати подробиці',
            resetButtonTitle: 'Очистити пошук',
            backButtonTitle: 'Закрити пошук',
            noResultsText: 'Збігів не знайдено',
            footer: { selectText: 'Відкрити', navigateText: 'Перейти', closeText: 'Закрити' },
          },
        },
      },
    },
  },
})
