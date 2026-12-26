<script setup lang="ts">
import type { Paper } from "../app/data"
defineProps<{ paper: Paper }>()
</script>
<template>
  <article class="sample">
    <div>研页学术文库 / 示例排版</div>
    <h2>{{ paper.title }}</h2>
    <p class="text-center">{{ paper.authors }}</p>
    <h3>摘要</h3>
    <p>
      本文为交互原型提供阅读示例。我们将文献的检索结果按主题归类，并比较语义相似度、主题相关性与原文证据之间的关系。以下图表为虚构数据，仅用于演示。
    </p>
    <svg viewBox="0 0 400 142">
      <path
        v-for="i in 6"
        :key="i"
        :d="'M10 ' + i * 20 + 'h380'"
        stroke="#d3dce1"
      />
      <template v-if="Number(paper.id.slice(-1)) % 2">
        <g v-for="i in 8" :key="i">
          <rect
            v-for="j in 3"
            :key="j"
            :x="i * 42 + j * 10 - 25"
            :y="118 - ((i * 6 + j * 18) % 95)"
            :height="(i * 6 + j * 18) % 95"
            width="9"
            :fill="['#e19c60', '#708dd4', '#267b7e'][j - 1]"
          />
        </g>
      </template>
      <template v-else>
        <path
          d="M10 99L60 69 110 82 160 39 220 55 280 38 340 20 390 12V120H10Z"
          fill="#d7ece5"
        />
        <path
          d="M10 99L60 69 110 82 160 39 220 55 280 38 340 20 390 12"
          stroke="#226a61"
          fill="none"
          stroke-width="4"
        />
        <path
          d="M10 114L60 98 110 66 160 87 220 65 280 68 340 27 390 35"
          stroke="#d59048"
          fill="none"
          stroke-width="4"
        />
      </template>
    </svg>
    <p class="text-center">图 1　不同分组下的检索结果</p>
    <div style="columns: 2">
      <h3>一、研究背景</h3>
      <p>
        在探索新课题时，研究者往往需要查阅多个方向的文献。将已有论文关联到多个课题，可以帮助我们重新梳理研究思路。在开展研究综述之前，建议先阅读原文，并核实资料的出处、时间和适用条件。
      </p>
      <h3>二、研究方法</h3>
      <p>
        选择同一研究主题的资料，比较不同方法在数据集、评价指标及使用场景上的差异，整理可能影响结论的因素。上传真实
        PDF 即可查看文件原始排版。
      </p>
    </div>
  </article>
</template>
