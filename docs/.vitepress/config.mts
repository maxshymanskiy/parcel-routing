import { defineConfig } from 'vitepress'

export default defineConfig({
  lang: 'en',
  title: 'Parcel Routing',
  description: 'Documentation for integrating Parcel Routing and preparing orders.',
  base: '/docs/',
  srcExclude: ['**/!(index|partner-api|browser-demo|cabinet-api|batches-api).md'],
  markdown: {
    theme: { light: 'github-light', dark: 'github-dark' },
    codeCopyButtonTitle: 'Копіювати код',
    config(md) {
      const renderCode = md.renderer.rules.code_inline!
      md.renderer.rules.code_inline = (tokens, index, options, env, renderer) => {
        const token = tokens[index]
        const method = /^(GET|POST|PUT|PATCH|DELETE) \/api\//.exec(token.content)?.[1]
        if (method) token.attrSet('class', `api-endpoint api-${method.toLowerCase()}`)
        return renderCode(tokens, index, options, env, renderer)
      }
    },
  },
  themeConfig: {
    nav: [
      { text: 'Огляд', link: '/' },
      { text: 'Партнерський API', link: '/partner-api' },
      { text: 'Демо', link: '/browser-demo' },
    ],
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
    outline: { level: [2, 3], label: 'На цій сторінці' },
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
