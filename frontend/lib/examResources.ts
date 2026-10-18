/** 仅收录已检索到的发布者页面元数据；不包含视频正文、讲义或题目。 */
export const EXAM_RESOURCE_CHECKED_ON = "2026-10-15";

export const EXAM_RESOURCES = [
  {
    id: "large-numbers",
    title: "资料分析｜数值难算怎么办？五位数那种……",
    url: "https://www.bilibili.com/video/BV1VL4y1h7hw/",
    publisher: "花生十三-公考行测",
    publishedOn: "2021-09-06",
    kind: "公开视频",
    access: "公开投稿页面；播放及登录要求以 B 站为准。",
    use: "完成读表、单位与时期训练后，计算大数感到吃力时选看。它不替代读表入门。",
    skillIds: [] as string[],
  },
  {
    id: "shares-practice",
    title: "公考必备：415份数法，假设分配练习",
    url: "https://www.bilibili.com/video/BV1up4y1X7Xz/",
    publisher: "花生十三-公考行测",
    publishedOn: "2020-05-27",
    kind: "公开视频",
    access: "公开投稿页面；播放及登录要求以 B 站为准。",
    use: "学过增长量、增长率和基期关系后，作为份数思路的补充练习。",
    skillIds: ["growth", "base"],
  },
  {
    id: "allocation",
    title: "“假设分配法”最新详细讲解及应用，包括增长率为负的情况",
    url: "https://www.bilibili.com/video/BV1QG411c75n/",
    publisher: "花生十三-公考行测",
    publishedOn: "2022-11-07",
    kind: "公开视频",
    access: "公开投稿页面；标题中的“最新”为原题名，不表示当前最新版本。",
    use: "现期与基期关系稳定后再选看；长视频可另留时间，不必当天看完。",
    skillIds: ["base"],
  },
  {
    id: "negative-growth",
    title: "最爱问TOP5——假设分配法：增长率为负数的时候怎么用~",
    url: "https://www.bilibili.com/video/BV1hg411u7ii/",
    publisher: "花生十三-公考行测",
    publishedOn: "2021-07-07",
    kind: "公开视频",
    access: "公开投稿页面；播放及登录要求以 B 站为准。",
    use: "已学现期与基期、但遇到减少情形仍容易列错式时选看。",
    skillIds: ["base"],
  },
  {
    id: "course-directory",
    title: "花生十三：行测3大模块基础入门课",
    url: "https://www.bilibili.com/cheese/play/ep43264",
    publisher: "花生十三-公考行测",
    publishedOn: "",
    kind: "课程目录",
    access: "检索页面标注付费内容、部分试看、课程已停售；不能据此获取完整讲义。",
    use: "用于查找 ABRX 四量关系及比重等章节。当前专项先完成三个基础节点，比重留作后续。",
    skillIds: [] as string[],
  },
  {
    id: "author-updates",
    title: "花生十三本人微博 · 讲义与课程动态",
    url: "https://www.weibo.com/peanut013",
    publisher: "花生十三",
    publishedOn: "",
    kind: "讲义线索",
    access: "检索结果可见系统班讲义发货动态；尚未核实可直接下载的完整官方 PDF。",
    use: "核对讲义版本、配套课程和勘误入口；可按本人主页指引进一步查找。",
    skillIds: [] as string[],
  },
];

export function resourcesForSkill(skillId: string) {
  return EXAM_RESOURCES.filter(resource => resource.skillIds.includes(skillId));
}
