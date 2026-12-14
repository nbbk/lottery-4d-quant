<template>
  <div class="methodology-layout">
    <section class="surface-panel article-panel">
      <h2>系统研究流程</h2>
      <div class="flow-line"><span>01</span><div><strong>官方历史数据</strong><p>排列5与7星彩分别采集、分别建模；开奖号按字符串保存，避免前导零丢失。</p></div></div>
      <div class="flow-line"><span>02</span><div><strong>统一四维概率分布</strong><p>每个模型先产生 P(0000)…P(9999)，概率总和严格为1。</p></div></div>
      <div class="flow-line"><span>03</span><div><strong>聚合六个榜单</strong><p>头尾HT、T123、T124、T134、T234和EXACT4均从同一概率分布求和或展开。</p></div></div>
      <div class="flow-line"><span>04</span><div><strong>滚动样本外回测</strong><p>预测第 N 期时只使用此前数据。同一榜单的档位逐级包含。三字定位新增 128、256、512 组，对应随机基准为 12.8%、25.6%、51.2%。四字定位在 Top 72 之后还支持 128、256、512、1024 组，对应随机基准为 1.28%、2.56%、5.12%、10.24%。</p></div></div>
      <div class="flow-line"><span>05</span><div><strong>随机基准与多重检验</strong><p>展示命中率、基础覆盖率、Lift、Wilson区间、单侧P值和Bonferroni校正。</p></div></div>
    </section>
    <aside class="stack-lg">
      <section class="surface-panel"><h3>自然覆盖率</h3><table class="baseline-table"><thead><tr><th>目标</th><th>单组</th><th>Top 72</th></tr></thead><tbody><tr><td>头尾</td><td>1%</td><td>72%</td></tr><tr><td>单类三字</td><td>0.1%</td><td>7.2%</td></tr><tr><td>四字</td><td>0.01%</td><td>0.72%</td></tr></tbody></table></section>
      <section class="surface-panel danger-panel"><el-icon><WarningFilled /></el-icon><h3>必须允许“没有信号”</h3><p>模型复杂不等于更准。若封闭测试不能稳定超过均匀随机基准，系统应明确给出未发现可重复信号，而不是挑选看起来顺眼的历史结果。</p></section>
      <section class="surface-panel"><h3>内置模型</h3><ul class="plain-list"><li>均匀随机基准</li><li>位置贝叶斯平滑</li><li>指数衰减位置频率</li><li>两位联合贝叶斯校正</li></ul></section>
    </aside>
  </div>
</template>
