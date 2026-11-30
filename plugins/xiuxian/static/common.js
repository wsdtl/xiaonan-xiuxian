// 网页层固定提示：接口只给状态/字段，文案由前端出。
window.XN_TEXT = {
  noPublic: '还没有人打开网页读取开关.先在聊天里发[网页资源公开].',
  locationMissing: '当前角色的位置记录缺失，无法执行此命令。请联系管理员核对存档。',
  notice(value) {
    if (value === 'location_missing') return this.locationMissing;
    return value || '';
  },
};
