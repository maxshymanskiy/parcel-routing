import { defineConfig } from 'vitepress'

export default defineConfig({
  lang: 'uk',
  title: 'Parcel Routing',
  description: 'Документація з підключення Parcel Routing та роботи із замовленнями.',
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
    darkModeSwitchLabel: 'Тема',
    lightModeSwitchTitle: 'Світла тема',
    darkModeSwitchTitle: 'Темна тема',
    skipToContentLabel: 'Перейти до вмісту',
    notFound: {
      title: 'Сторінку не знайдено',
      quote: 'Перевірте адресу або поверніться на головну.',
      linkText: 'На головну',
      linkLabel: 'На головну',
    },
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
