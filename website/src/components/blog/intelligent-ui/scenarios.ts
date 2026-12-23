import type { Component } from "./surface";

export interface Scenario {
  name: string;
  question: string;
  before: string;
  surface: Component;
  after: string;
}

export const SCENARIOS: readonly Scenario[] = [
  {
    name: "Running",
    question: "How did my running go this autumn?",
    before: "You ran more and got faster. The jump at the end is the one thing I would watch.",
    surface: {
      type: "stack",
      children: [
        {
          type: "columns",
          children: [
            {
              type: "metric",
              label: "Distance (km)",
              value: "142",
              delta: "38 more than last autumn",
              sparkline: [7, 8, 9, 9, 11, 12, 10, 13, 14, 15, 16, 18],
            },
            {
              type: "metric",
              label: "Pace per km",
              value: "5:41",
              delta: "12 seconds faster",
              sparkline: [353, 352, 350, 349, 348, 346, 347, 345, 343, 342, 341, 341],
            },
            { type: "metric", label: "Longest (km)", value: "16.2", caption: "29 November" },
          ],
        },
        {
          type: "chart",
          chart_type: "bar",
          title: "One row of dots per kilometre",
          highlight: "W10 W11 W12",
          unit: "km",
          labels: ["W1", "W2", "W3", "W4", "W5", "W6", "W7", "W8", "W9", "W10", "W11", "W12"],
          series: [{ name: "Distance", values: [7, 8, 9, 9, 11, 12, 10, 13, 14, 15, 16, 18] }],
        },
        {
          type: "callout",
          tone: "warning",
          title: "Watch the last three weeks",
          content: "Weekly distance rose from 14 to 18 km. An easier week now would help.",
        },
      ],
    },
    after: "Want me to plan an easier week?",
  },
  {
    name: "Spending",
    question: "Where did my money go in November?",
    before: "Mostly rent, as usual. Eating out is the part that grew.",
    surface: {
      type: "stack",
      children: [
        {
          type: "chart",
          chart_type: "donut",
          title: "November",
          highlight: "Eating out",
          unit: "€",
          labels: ["Rent", "Groceries", "Eating out", "Transport", "Other"],
          series: [{ name: "Spent", values: [950, 300, 275, 125, 150] }],
        },
        {
          type: "chart",
          chart_type: "line",
          title: "Eating out, last six months",
          unit: "€",
          labels: ["Jun", "Jul", "Aug", "Sep", "Oct", "Nov"],
          series: [{ name: "Eating out", values: [140, 155, 190, 175, 230, 275] }],
        },
        {
          type: "callout",
          tone: "info",
          title: "€45 more than October",
          content: "Four of the eleven meals were on the same weekend.",
        },
      ],
    },
    after: "I can set a reminder for when you pass €200.",
  },
  {
    name: "A day out",
    question: "Plan Saturday for us. Nothing too early.",
    before: "Here is a slow start, one long walk and dinner close to home.",
    surface: {
      type: "stack",
      children: [
        {
          type: "timeline",
          events: [
            { title: "Late breakfast", time: "10:30", status: "active", description: "The café by the market." },
            { title: "Walk along the river", time: "12:00", status: "pending", description: "About 7 km, mostly flat." },
            { title: "Museum", time: "15:30", status: "pending", description: "In case of rain, go here first." },
            { title: "Dinner", time: "19:00", status: "pending", description: "Ten minutes from home." },
          ],
        },
        {
          type: "columns",
          children: [
            { type: "metric", label: "Walking", value: "7 km" },
            { type: "metric", label: "Budget", value: "€95", caption: "for two" },
          ],
        },
      ],
    },
    after: "Tell me what to move and I will redo the times.",
  },
  {
    name: "Laptops",
    question: "Compare these three laptops for me.",
    before: "B is the one I would buy. C only wins if you need the bigger screen.",
    surface: {
      type: "stack",
      children: [
        {
          type: "table",
          columns: [
            { key: "name", label: "Laptop" },
            { key: "price", label: "Price €" },
            { key: "battery", label: "Battery h" },
            { key: "weight", label: "Weight kg" },
          ],
          rows: [
            { name: "Laptop A", price: 899, battery: 9, weight: 1.6 },
            { name: "Laptop B", price: 1149, battery: 15, weight: 1.2 },
            { name: "Laptop C", price: 1399, battery: 12, weight: 1.9 },
          ],
        },
        {
          type: "chart",
          chart_type: "bar",
          title: "Battery life, one row per hour",
          highlight: "B",
          unit: "h",
          labels: ["A", "B", "C"],
          series: [{ name: "Battery", values: [9, 15, 12] }],
        },
        {
          type: "callout",
          tone: "success",
          title: "Why B",
          content: "Six more hours than A and the lightest of the three, for €250 more.",
        },
      ],
    },
    after: "Click a column to sort it your way.",
  },
];
