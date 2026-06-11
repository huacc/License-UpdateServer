/** AntD Modal 在 jsdom 中不会触发动画结束事件，测试环境关闭动画以保证弹窗状态可稳定卸载。 */
export const testOnlyModalMotionProps =
  import.meta.env.MODE === 'test' ? { maskTransitionName: '', transitionName: '' } : {}
