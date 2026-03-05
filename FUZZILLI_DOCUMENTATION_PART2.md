# Fuzzilli 项目完整技术文档 (第二部分)

## 模糊测试引擎

### 1. MutationEngine (变异引擎)

#### 核心算法

MutationEngine 是 Fuzzilli 的核心模糊测试引擎，遵循典型的变异式模糊测试流程：

```swift
public override func fuzzOne(_ group: DispatchGroup) {
    var parent = fuzzer.corpus.randomElementForMutating()
    parent = prepareForMutating(parent)
    
    for _ in 0..<numConsecutiveMutations {
        var mutator = fuzzer.mutators.randomElement()
        
        // 尝试生成变异程序
        for _ in 0..<maxAttempts {
            if let result = mutator.mutate(parent, for: fuzzer) {
                result.contributors.formUnion(parent.contributors)
                mutator.addedInstructions(result.size - parent.size)
                mutatedProgram = result
                break
            } else {
                mutator.failedToGenerate()
                mutator = fuzzer.mutators.randomElement()
            }
        }
        
        guard let program = mutatedProgram else { continue }
        
        let outcome = execute(program)
        
        // 如果执行成功，继续变异该程序
        if .succeeded == outcome {
            parent = program
        }
    }
}
```

#### 高级策略

**连续变异**: 对样本进行 N 次连续变异（默认 5 次）
- 只有成功的变异才会被继续变异
- 如果导致运行时异常，则回退到上一个有效版本

**类型感知**: 使用 JSTyper 进行类型推断
- 支持类型感知和非类型感知的变异器
- 平衡正确性和多样性

**语义正确性保证**:
- 只变异有效的程序
- 每次变异只有较低概率将有效程序变为无效
- 通过 revert 机制保持高正确率

### 2. HybridEngine (混合引擎)

#### 设计理念

HybridEngine 结合了代码生成和现有变异的优势：

1. **手动引导**: 通过 ProgramTemplates 配置生成程序的形状和方面
2. **简化生成器**: 依赖变异器使生成的代码更有趣或更正确
3. **防止过专业化**: 通过随机变异提高代码多样性
4. **学习机制**: 通过覆盖反馈学习有趣的代码片段

#### 核心算法

```swift
public override func fuzzOne(_ group: DispatchGroup) {
    // 1. 选择随机程序模板
    let template = fuzzer.programTemplates.randomElement()
    
    // 2. 从模板生成程序
    let program = template.generate(using: fuzzer)
    
    // 3. 执行生成的程序
    let outcome = execute(program)
    
    // 4. 如果成功，进一步变异
    if .succeeded == outcome {
        mutateFurther(program, group: group)
    }
}
```

#### ProgramTemplates 示例

```swift
ProgramTemplate("JITFunction") { b in
    // 生成随机前缀和一些随机代码
    b.buildPrefix()
    b.build(n: 5)
    
    // 生成一个较大的函数及其签名
    let f = b.buildPlainFunction(with: b.randomParameters()) { args in
        assert(args.count > 0)
        b.build(n: 30)
        b.doReturn(b.randomJsVariable())
    }
    
    // 触发 JIT 优化
    b.buildRepeatLoop(n: 100) { _ in
        b.callFunction(f, withArgs: b.randomArguments(forCalling: f))
    }
}
```

### 3. MultiEngine (多引擎调度器)

在不同引擎之间调度，结合各自优势：

```swift
let mutationEngine = MutationEngine(numConsecutiveMutations: 5)
let hybridEngine = HybridEngine(numConsecutiveMutations: 5)
let engines = WeightedList<FuzzEngine>([
    (mutationEngine, 1),
    (hybridEngine, 1),
])
let multiEngine = MultiEngine(
    engines: engines,
    initialActive: mutationEngine,
    iterationsPerEngine: 10000
)
```

---

## 核心组件详解

### 1. Corpus (语料库)

#### 协议定义

```swift
public protocol Corpus : ComponentBase {
    var size: Int { get }
    var isEmpty: Bool { get }
    var supportsFastStateSynchronization: Bool { get }
    
    func add(_ program: Program, _ aspects: ProgramAspects)
    func randomElementForSplicing() -> Program
    func randomElementForMutating() -> Program
    func allPrograms() -> [Program]
    func exportState() throws -> Data
    func importState(_ buffer: Data) throws
}
```

#### BasicCorpus (基础语料库)

**管理策略:**
- 样本至少被变异 N 次后才可能被丢弃（`--minMutationsPerSample`）
- 保持最小样本数（`--minCorpusSize`，默认 1000）
- 可选的最大样本数限制（`--maxCorpusSize`）

#### MarkovCorpus (马尔可夫语料库)

基于马尔可夫链的语料库管理算法：
- 根据覆盖率边的频率调整样本权重
- 自动丢弃低边缘覆盖率的样本
- 通过 dropout 率确保不同实例间的多样性

### 2. Minimizer (最小化器)

#### 目标

移除程序中不必要的代码，同时保留触发新行为的能力。

#### 算法流程

1. **通用指令约简**: 
   - 逐个移除指令，检查是否仍触发新边缘
   - 重复直到无法进一步约简

2. **内联约简**:
   - 尝试将函数调用内联到调用点
   - 移除不必要的函数定义

3. **其他约简**:
   - 转换 guarded 操作为 unguarded
   - 移除不必要的函数参数
   - 合并包含相同值的变量
   - 简化复杂指令

#### 最小化限制

通过 `--minimizationLimit=N` 控制：
- 保留原始指令的至少 N%
- 避免"过度最小化"
- 保留可能有利于未来变异的代码片段

### 3. Evaluator (评估器)

#### ProgramCoverageEvaluator

基于代码覆盖率评估程序：

```swift
public class ProgramCoverageEvaluator : ComponentBase, ProgramEvaluator {
    public func evaluate(_ execution: Execution) -> ProgramAspects? {
        // 提取覆盖率位图
        let bitmap = extractCoverageBitmap(execution)
        
        // 计算新的覆盖率边
        let newEdges = computeNewEdges(bitmap)
        
        if !newEdges.isEmpty {
            return ProgramAspects(newEdges: newEdges)
        }
        
        return nil
    }
}
```

#### 确定性检查

为确保样本质量，Fuzzilli 会：
1. 多次执行新发现的样本（至少 5 次，最多 50 次）
2. 计算每次执行的有趣方面的交集
3. 只有当交集稳定时才认为样本是确定性的

### 4. JavaScriptEnvironment (环境模型)

#### 功能

提供 JavaScript 运行时环境的静态模型：
- 内置对象（Object、Array、Function 等）
- 属性名称和方法
- 类型信息和签名

#### 示例

```swift
// 环境模型定义
additionalBuiltins: [
    "eval": .function([.string] => .anything),
    "Math": .object(properties: ["sin", "cos", ...]),
    "Uint8Array": .constructor([.integer] => .typedArray(.uint8))
]
```

---

## 代码生成系统

### CodeGenerator (代码生成器)

#### 定义

```swift
CodeGenerator("IntegerGenerator") { b in
    b.loadInt(b.genInt())
}

CodeGenerator("ComparisonGenerator", inputs: (.anything, .anything)) { b, lhs, rhs in
    b.compare(lhs, with: rhs, using: chooseUniform(from: allComparators))
}
```

#### 输入要求

- `.required(type1, type2, ...)`: 严格要求输入类型
- `.preferred(type1, type2, ...)`: 偏好某种类型，但可以使用其他类型
- `.anything`: 任意类型

#### 权重系统

每个生成器有权重，决定被选择的概率：

```swift
let codeGenerators = WeightedList([
    (ExplorationMutator(), 3),
    (CodeGenMutator(), 2),
    (IntegerGenerator(), 5),
    // ...
])
```

### 主要代码生成器

#### 值生成器

必须始终生成新变量且不能失败：
- `IntegerGenerator`: 生成整数
- `FloatGenerator`: 生成浮点数
- `StringGenerator`: 生成字符串
- `BooleanGenerator`: 生成布尔值

#### 操作生成器

- `BinOpGenerator`: 二元运算（+、-、*、/等）
- `UnaryOpGenerator`: 一元运算（!、-、typeof 等）
- `CompareGenerator`: 比较运算（==、!=、<、>等）
- `BitwiseOpGenerator`: 位运算

#### 对象访问生成器

- `PropertyLoadGenerator`: 加载属性
- `PropertyStoreGenerator`: 存储属性
- `MethodCallGenerator`: 调用方法
- `ComputedPropertyGenerator`: 计算属性访问

#### 函数相关生成器

- `PlainFunctionGenerator`: 生成普通函数
- `FunctionCallGenerator`: 调用函数
- `ArrowFunctionGenerator`: 生成箭头函数
- `ClassGenerator`: 生成类定义

#### 控制流生成器

- `IfElseGenerator`: 条件语句
- `ForLoopGenerator`: for 循环
- `WhileLoopGenerator`: while 循环
- `DoWhileLoopGenerator`: do-while 循环

### WasmCodeGenerators

WebAssembly 相关的代码生成器（需启用`--wasm`）：
- `WasmModuleGenerator`: 生成 Wasm 模块
- `WasmFunctionGenerator`: 生成 Wasm 函数
- `WasmCallGenerator`: 调用 Wasm 函数

---

## 变异器系统

### 1. InputMutator (输入变异器)

**功能**: 替换指令的输入变量以变异程序的数据流

**类型感知模式**:
- `.aware`: 类型感知，只替换为兼容类型
- `.loose`: 宽松模式，可以替换为任意类型
- `.none`: 无类型感知

**示例**:
```
// 原始
SetProperty v3, 'foo', v4

// 变异后
SetProperty v3, 'foo', v2  // v2 替换 v4
```

### 2. OperationMutator (操作变异器)

**功能**: 变异操作的参数

**示例**:
```
// 原始
v4 <- BinaryOperation v1 '+' v2

// 变异后
v4 <- BinaryOperation v1 '/' v2  // '+' 变为 '/'
```

### 3. SpliceMutator (拼接变异器)

**功能**: 将一个程序的自包含部分复制到另一个程序

**策略**:
- 简单拼接：直接复制指令序列
- 变量重映射：将源程序的变量映射到宿主程序的兼容变量
- 概率性 remap：基于类型兼容性

**示例**:
```javascript
// 宿主程序
... existing code

// 拼接进来的代码（来自另一个程序）
v14 <- LoadBuiltin 'Math'
v15 <- CallMethod v14, 'sin', [v3]  // v3 是宿主程序的变量

... existing code
```

### 4. CodeGenMutator (代码生成变异器)

**功能**: 在程序的随机位置生成新代码

**生成方式**:
- 运行代码生成器
- 从语料库中的其他程序复制指令（splicing）

### 5. ExplorationMutator (探索变异器)

**功能**: 使用运行时类型信息执行更智能的变异

**算法**:
1. 在程序中插入 `Explore` 操作
2. 执行临时程序，`Explore` 会：
   - 在运行时检查变量类型（使用 typeof、Object.getOwnPropertyNames）
   - 选择有用的操作（加载属性、调用方法等）
   - 报告回 Fuzzilli
3. 用具体操作替换 Explore 操作

**结果**: 即使静态不知道类型，也能执行有用操作

### 6. ProbingMutator (探测变异器)

**功能**: 确定现有值的使用方式，特别是检测对象上应存在的属性

**算法**:
1. 在程序中插入 `Probe` 操作
2. 执行临时程序，`Probe` 会：
   - 将对象的 prototype 替换为 Proxy
   - 记录对所有不存在属性的访问
   - 发送回 Fuzzilli
3. 安装缺失的属性和回调

**用途**:
- 检测是否触发回调（valueOf、Proxy trap）
- 确定 builtin API 的参数要求
- 使现有代码更有用

### 7. FixupMutator (修复变异器)

**功能**: 修复/改进现有代码

**目标**:
- 移除不必要的 try-catch 块
- 修复对不存在属性和元素的访问（TODO）
- 修复无效的函数/方法/构造函数调用（TODO）
- 修复产生 NaN 的算术运算（TODO）

**状态**: 仍在开发中，目前主要用于移除不必要的 guards

---

## 程序提升 (Lifting)

### JavaScriptLifter

#### 功能

将 FuzzIL 程序转换为 JavaScript 代码。

#### 提升选项

```swift
public struct LiftingOptions: OptionSet {
    public static let includeComments = LiftingOptions(rawValue: 1 << 0)
    public static let includeLineNumbers = LiftingOptions(rawValue: 1 << 1)
}
```

#### 提升策略

**简单提升**:
- 直接翻译每条 FuzzIL 指令
- 保留所有中间变量

```javascript
const v4 = a1 + a2;
a3.foo = v4;
```

**表达式内联**:
- 内联中间表达式
- 生成更简洁的代码

```javascript
a3.foo = a1 + a2;
```

#### 特殊处理

**Guarded 操作**:
```javascript
// FuzzIL: CallFunction v3, [v5, v6] (guarded)
// JavaScript:
try { v3(v5, v6); } catch {};
```

**块结构**:
```javascript
// FuzzIL: BeginFor ... EndFor
// JavaScript:
for (...) {
    ...
}
```

**函数定义**:
```javascript
// FuzzIL: BeginPlainFunctionDefinition ... EndPlainFunctionDefinition
// JavaScript:
function f0(a1, a2, a3) {
    ...
}
```

### 提升配置

#### ECMA 版本

支持不同的 ECMAScript 版本：
- ES5
- ES2015 (ES6)
- ES2016+

#### 前后缀代码

可以在提升的程序中添加自定义前后缀：

```swift
let lifter = JavaScriptLifter(
    prefix: "'use strict';",
    suffix: "// End of program",
    ecmaVersion: .es2015,
    environment: environment
)
```

---

## 执行模型

### REPRL (Read-Eval-Print-Reset-Loop)

#### 设计理念

REPRL 是一种持久化执行模式，用于提高执行效率：

1. **启动一次**: 启动目标 JS 引擎进程
2. **执行脚本**: 发送脚本并执行
3. **重置状态**: 重置全局状态
4. **等待下一个**: 等待下一个脚本

**优势**:
- 避免进程创建开销
- 减少引擎初始化开销
- 显著提高执行速度

#### 实现细节

```swift
public class REPRL: ComponentBase, ScriptRunner {
    private let maxExecsBeforeRespawn: Int  // 多少次执行后重启进程
    
    public func run(_ script: String, withTimeout timeout: UInt32) -> Execution {
        execsSinceReset += 1
        
        // 如果超过最大执行次数，重启进程
        if execsSinceReset > maxExecsBeforeRespawn {
            respawnProcess()
            execsSinceReset = 0
        }
        
        // 执行脚本
        let status = reprl_execute(context, script, timeout, &execTime)
        
        // 处理执行结果
        return parseExecutionStatus(status)
    }
}
```

#### 进程管理

**重启策略**:
- 每 N 次执行后重启（默认值因引擎而异）
- 防止内存泄漏累积
- 清理可能的污染状态

**错误处理**:
- 执行失败时重试（1 秒后）
- 连续失败 10 次后终止
- 记录诊断信息（如果启用）

### 执行结果

#### ExecutionOutcome

```swift
public enum ExecutionOutcome {
    case succeeded          // 成功执行
    case failed(Int)        // 执行失败（退出码）
    case crashed(Int)       // 崩溃（信号）
    case timedOut           // 超时
    case differential       // 差异执行（仅优化/未优化模式不同）
}
```

#### 执行时间

以微秒为单位测量：
```swift
execution.execTime = Double(execTime) / 1_000_000  // 转换为秒
```

### 诊断模式

启用 `--diagnostics` 时：
- 保存执行失败的脚本
- 跟踪 REPRL 实例上的执行
- 记录脚本缓冲区内容
