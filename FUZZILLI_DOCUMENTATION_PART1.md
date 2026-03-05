# Fuzzilli 项目完整技术文档

## 目录

1. [项目概述](#项目概述)
2. [项目结构](#项目结构)
3. [核心架构](#核心架构)
4. [技术栈](#技术栈)
5. [FuzzIL 中间语言](#fuzzil-中间语言)
6. [模糊测试引擎](#模糊测试引擎)
7. [核心组件详解](#核心组件详解)
8. [代码生成系统](#代码生成系统)
9. [变异器系统](#变异器系统)
10. [程序提升 (Lifting)](#程序提升-lifting)
11. [执行模型](#执行模型)
12. [覆盖率评估](#覆盖率评估)
13. [分布式模糊测试](#分布式模糊测试)
14. [构建与运行](#构建与运行)
15. [配置选项](#配置选项)
16. [实战应用](#实战应用)

---

## 项目概述

### 什么是 Fuzzilli

Fuzzilli 是一个基于自定义中间语言（FuzzIL）的覆盖引导模糊测试工具，专门用于测试动态语言解释器（主要是 JavaScript 引擎）。它通过变异和翻译 FuzzIL 程序来生成 JavaScript 代码，能够有效地发现 JavaScript 引擎中的深层漏洞。

### 核心理念

Fuzzilli 的设计基于以下核心理念：

1. **语法正确性优先**：通过 FuzzIL 中间语言确保生成的所有程序在语法上都是有效的 JavaScript 代码
2. **语义正确性**：努力生成语义正确的程序（不抛出异常），正确率目标通常在 50% 以上
3. **覆盖引导**：使用代码覆盖率作为指导指标，自动将模糊测试导向高复杂度的代码区域
4. **变异与生成结合**：结合变异式模糊测试和生成式模糊测试的优势

### 主要成就

Fuzzilli 已在多个主流 JavaScript 引擎中发现大量安全漏洞，包括：

- **WebKit/JavaScriptCore**: 超过 25 个 CVE，包括多个严重的 JIT 编译器漏洞
- **Gecko/SpiderMonkey**: 超过 30 个 CVE，涵盖类型混淆、内存损坏等漏洞
- **Chromium/V8**: 超过 10 个 CVE，包括 Turbofan 优化器漏洞
- **其他引擎**: Duktape、JerryScript、Hermes 等

---

## 项目结构

### 目录层次

```
fuzzilli/
├── Sources/                           # 源代码目录
│   ├── Fuzzilli/                      # 核心模糊测试库
│   │   ├── Base/                      # 基础组件
│   │   │   ├── Component.swift        # 组件基类
│   │   │   ├── Events.swift           # 事件系统
│   │   │   ├── ProgramBuilder.swift   # 程序构建器
│   │   │   ├── ContextGraph.swift     # 上下文图
│   │   │   └── Timers.swift           # 定时器 API
│   │   ├── CodeGen/                   # 代码生成
│   │   │   ├── CodeGenerators.swift   # 代码生成器定义
│   │   │   ├── CodeGeneratorWeights.swift  # 生成器权重
│   │   │   └── ProgramTemplates.swift # 程序模板
│   │   ├── Compiler/                  # JavaScript 到 FuzzIL 编译器
│   │   ├── Corpus/                    # 语料库管理
│   │   │   ├── Corpus.swift           # 语料库协议
│   │   │   ├── BasicCorpus.swift      # 基础语料库
│   │   │   └── MarkovCorpus.swift     # 马尔可夫语料库
│   │   ├── Engines/                   # 模糊测试引擎
│   │   │   ├── MutationEngine.swift   # 变异引擎
│   │   │   ├── HybridEngine.swift     # 混合引擎
│   │   │   └── MultiEngine.swift      # 多引擎调度
│   │   ├── Environment/               # JavaScript 环境模型
│   │   ├── Evaluation/                # 程序评估
│   │   │   └── ProgramCoverageEvaluator.swift
│   │   ├── Execution/                 # 程序执行
│   │   │   ├── REPRL.swift            # REPRL 执行模式
│   │   │   └── ScriptRunner.swift     # 脚本运行器协议
│   │   ├── FuzzIL/                    # FuzzIL 语言定义
│   │   │   ├── Operations.swift       # 操作定义
│   │   │   ├── Instruction.swift      # 指令结构
│   │   │   ├── Program.swift          # 程序表示
│   │   │   ├── TypeSystem.swift       # 类型系统
│   │   │   └── JSTyper.swift          # JavaScript 类型推断
│   │   ├── Lifting/                   # 程序提升
│   │   │   ├── Lifter.swift           # 提升器协议
│   │   │   └── JavaScriptLifter.swift # JavaScript 提升器
│   │   ├── Minimization/              # 程序最小化
│   │   │   └── Minimizer.swift        # 最小化器
│   │   ├── Modules/                   # 可选模块
│   │   │   ├── Statistics.swift       # 统计信息
│   │   │   ├── NetworkSync.swift      # 网络同步
│   │   │   ├── ThreadSync.swift       # 线程同步
│   │   │   └── Storage.swift          # 存储模块
│   │   ├── Mutators/                  # 变异器
│   │   │   ├── InputMutator.swift     # 输入变异器
│   │   │   ├── OperationMutator.swift # 操作变异器
│   │   │   ├── SpliceMutator.swift    # 拼接变异器
│   │   │   ├── CodeGenMutator.swift   # 代码生成变异器
│   │   │   ├── ExplorationMutator.swift # 探索变异器
│   │   │   ├── ProbingMutator.swift   # 探测变异器
│   │   │   └── FixupMutator.swift     # 修复变异器
│   │   ├── Protobuf/                  # Protobuf 序列化
│   │   └── Util/                      # 工具函数
│   ├── FuzzilliCli/                   # 命令行工具
│   │   ├── main.swift                 # CLI 入口
│   │   ├── Profiles/                  # 引擎配置文件
│   │   │   ├── V8Profile.swift
│   │   │   ├── JSCProfile.swift
│   │   │   ├── SpidermonkeyProfile.swift
│   │   │   └── ... (其他引擎)
│   │   └── TerminalUI.swift           # 终端 UI
│   ├── libcoverage/                   # 覆盖率测量 (C 实现)
│   ├── libreprl/                      # REPRL 执行库 (C 实现)
│   └── libsocket/                     # 网络通信库 (C 实现)
├── Targets/                           # 目标 JavaScript 引擎
│   ├── V8/                            # Google V8
│   ├── JavaScriptCore/                # WebKit JSC
│   ├── Spidermonkey/                  # Firefox SM
│   ├── QJS/                           # QuickJS
│   └── ... (其他引擎)
├── Cloud/                             # 云部署支持
│   ├── Docker/                        # Docker 配置
│   └── GCE/                           # Google Compute Engine
├── Docs/                              # 文档
│   ├── HowFuzzilliWorks.md            # 工作原理详解
│   └── ProcessingModel.md             # 处理模型
├── Tests/                             # 测试套件
│   └── FuzzilliTests/
└── Package.swift                      # Swift 包配置
```

---

## 核心架构

### 总体架构

Fuzzilli 的核心架构由以下关键组件组成：

1. **FuzzEngine**: 负责产生新程序并执行它们
   - MutationEngine: 基于变异的引擎
   - HybridEngine: 混合生成和变异的引擎
   - MultiEngine: 多引擎调度器

2. **ScriptRunner**: 执行目标语言的程序
   - REPRL (Read-Eval-Print-Reset-Loop): 持久化执行模式

3. **Corpus**: 存储有趣的样本并提供给核心模糊测试器

4. **Environment**: 了解运行时环境（内置函数、属性名、方法名）

5. **Minimizer**: 最小化崩溃和有趣的程序

6. **Evaluator**: 根据覆盖率等指标评估样本

7. **Lifter**: 将 FuzzIL 程序翻译成目标语言（JavaScript）

8. **Modules**: 可选的功能模块
   - Statistics: 收集统计信息
   - NetworkSync: 网络同步（分布式模糊测试）
   - ThreadSync: 线程同步（多进程模糊测试）
   - Storage: 将崩溃程序存储到磁盘

### 事件驱动设计

Fuzzilli 采用事件驱动架构，组件之间通过事件进行松耦合交互：

**核心事件类型：**

- **生命周期事件**: Initialized, Shutdown, ShutdownComplete
- **程序发现事件**: ProgramGenerated, ValidProgramFound, CrashFound, InterestingProgramFound
- **执行事件**: PreExecute, PostExecute
- **日志事件**: Log
- **分布式事件**: Synchronized, ChildNodeConnected, ChildNodeDisconnected

### 处理模型

**线程模型：**
- 每个 Fuzzer 实例运行在独立的 DispatchQueue 上（串行队列）
- 所有与 Fuzzer 的交互必须在其 dispatch queue 上进行
- 保证了内部状态的线程安全性
- 支持多线程 worker 实例通过 ThreadSync 模块同步

**状态机：**
```
uninitialized → waiting → corpusGeneration/fuzzing
             → corpusImport → fuzzing
             → corpusGeneration → fuzzing
             → fuzzing
```

---

## 技术栈

### 编程语言

- **Swift 5.7+**: 主要实现语言，用于核心模糊测试逻辑
- **C**: 性能关键模块（覆盖率测量、REPRL 执行、网络通信）

### 核心依赖

```swift
dependencies: [
    .package(url: "https://github.com/apple/swift-protobuf.git", exact: "1.35.0"),
    .package(url: "https://github.com/apple/swift-collections.git", 
             .upToNextMinor(from: "1.2.0"))
]
```

### 构建系统

- **Swift Package Manager (SPM)**: 依赖管理和构建
- **Clang >= 4.0**: 用于编译带覆盖率插桩的 JavaScript 引擎

### 平台支持

- **macOS**: 主要开发平台（最低 macOS 13）
- **Linux**: 支持（需要额外链接 rt 库）
- **Docker**: 完整的容器化支持
- **Google Compute Engine**: 云部署支持

---

## FuzzIL 中间语言

### 设计目标

FuzzIL 是 Fuzzilli 的核心创新，设计用于：

1. **便于代码变异**: 简化控制流和数据流的变异操作
2. **静态可分析性**: 支持类型推断和静态分析
3. **易于提升到 JavaScript**: 可以转换为等效的 JavaScript 代码
4. **保证正确性**: 确保生成的 JavaScript 代码语法正确

### 语言特性

#### 基本属性

1. **指令列表**: FuzzIL 程序是指令的线性序列
2. **变量唯一性**: 每个输出都是新变量，变量只能重新赋值通过专门的 Reassign 操作
3. **定义前使用**: 所有变量在使用前必须已定义
4. **无立即数**: 指令的输入只能是变量，没有立即数
5. **块结构**: 控制流通过块（block）表达，有 Begin 和 End 操作

#### 指令格式

```
v0 <- LoadInteger '42'           // 基本指令
v1 <- BinaryOperation v0 '+' v2  // 多输入指令
BeginFor v0, '<', v1 -> v3       // 块开始（有内部输出）
   ... instructions ...
EndFor                           // 块结束
```

### 类型系统

#### 基础类型

```swift
static let nothing     = BaseType([])
static let undefined   = BaseType(rawValue: 1 << 0)
static let integer     = BaseType(rawValue: 1 << 1)
static let bigint      = BaseType(rawValue: 1 << 2)
static let float       = BaseType(rawValue: 1 << 3)
static let boolean     = BaseType(rawValue: 1 << 4)
static let string      = BaseType(rawValue: 1 << 5)
static let regexp      = BaseType(rawValue: 1 << 6)
static let object      = BaseType(rawValue: 1 << 7)
static let function    = BaseType(rawValue: 1 << 8)
static let constructor = BaseType(rawValue: 1 << 9)
static let iterable    = BaseType(rawValue: 1 << 10)
static let anything    = BaseType([所有基础类型])
```

#### 类型操作符

1. **Union (`|`)**: 表示变量可能是多种类型之一
2. **Intersection (`&`)**: 计算类型的交集
3. **Merge (`+`)**: 表示变量同时具有多种类型的特性

示例：
- JavaScript 字符串：`.string + .object(...) + .array`
- JavaScript 函数：`.function(...) + .object(...)`

### Guarded 操作

FuzzIL 支持"guarded"操作，用于处理可能抛出异常的情况：

```
CallFunction v3, [v5, v6] (guarded)
```

提升为 JavaScript:
```javascript
try { v3(v5, v6); } catch {};
```
