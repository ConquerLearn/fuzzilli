# Fuzzilli 二次开发核心指南

## 文档目的

本文档旨在帮助开发者理解 Fuzzilli 的核心模块架构，以便进行二次开发。将详细介绍各个核心模块的功能、扩展点以及开发建议。

---

## 目录

1. [整体架构概览](#整体架构概览)
2. [核心模块详解](#核心模块详解)
   - [2.1 FuzzEngine (模糊测试引擎)](#21-fuzzengine-模糊测试引擎)
   - [2.2 Mutator (变异器)](#22-mutator-变异器)
   - [2.3 CodeGenerator (代码生成器)](#23-codegenerator-代码生成器)
   - [2.4 ProgramBuilder (程序构建器)](#24-programbuilder-程序构建器)
   - [2.5 Corpus (语料库)](#25-corpus-语料库)
   - [2.6 Lifter (提升器)](#26-lifter-提升器)
   - [2.7 Evaluator (评估器)](#27-evaluator-评估器)
   - [2.8 Minimizer (最小化器)](#28-minimizer-最小化器)
   - [2.9 Module (可选模块)](#29-module-可选模块)
   - [2.10 Profile (配置文件)](#210-profile-配置文件)
3. [二次开发优先级](#二次开发优先级)
4. [常见扩展场景](#常见扩展场景)
5. [开发最佳实践](#开发最佳实践)
6. [调试技巧](#调试技巧)

---

## 整体架构概览

### 核心层次结构

```
┌─────────────────────────────────────────┐
│          Fuzzer.swift (核心控制器)       │
│  - 状态管理                              │
│  - 事件分发                              │
│  - 组件协调                              │
└──────────────┬──────────────────────────┘
               │
    ┌──────────┼──────────┐
    │          │          │
┌───▼───┐  ┌──▼───┐  ┌──▼────┐
│ Engine│  │Corpus│  │Evaluator│
│ (策略)│  │(数据)│  │ (评分)  │
└───┬───┘  └──┬───┘  └────┬───┘
    │         │           │
    │    ┌────▼────┐      │
    │    │Mutators │      │
    │    │Generators│     │
    │    └────┬────┘      │
    │         │           │
    └────┌───▼───┬────────┘
         │       │
    ┌────▼──┐ ┌─▼────┐
    │Lifter │ │Runner│
    │(翻译) │ │(执行)│
    └───────┘ └──────┘
```

### 组件基类

所有核心组件都继承自 `ComponentBase`：

```swift
public class ComponentBase: Component {
    public let name: String              // 组件名称
    weak var fuzzer: Fuzzer!             // 关联的 Fuzzer 实例
    let logger: Logger                   // 日志器
    
    var isInitialized: Bool {            // 初始化状态
        return fuzzer != nil
    }
    
    init(name: String) {
        self.name = name
        self.logger = Logger(withLabel: name)
    }
    
    // 初始化方法 - 子类重写此方法进行初始化
    func initialize() {
        // 子类实现
    }
}
```

**关键特性：**
- 自动注入 Fuzzer 实例
- 内置日志功能
- 统一的生命周期管理

---

## 核心模块详解

### 2.1 FuzzEngine (模糊测试引擎) ⭐⭐⭐

**重要性**: ★★★★★ (最核心的扩展点)

**文件位置**: `Sources/Fuzzilli/Engines/FuzzEngine.swift`

#### 核心功能

FuzzEngine 是模糊测试的策略引擎，负责：
1. 生成/变异程序
2. 执行程序
3. 处理执行结果（崩溃、有趣、无效等）

#### 类层次结构

```swift
public class FuzzEngine: ComponentBase {
    // 基类提供通用功能
    - postProcessor: 后处理器
    - execute(): 执行程序（包含结果处理）
    - fuzzOne(): 抽象方法，子类实现
}

// 具体实现
public class MutationEngine: FuzzEngine      // 变异引擎
public class HybridEngine: FuzzEngine        // 混合引擎
public class MultiEngine: FuzzEngine         // 多引擎调度器
public class GenerativeEngine: FuzzEngine    // 纯生成引擎
```

#### 核心方法

```swift
// 必须实现的核心方法
public func fuzzOne(_ group: DispatchGroup) {
    // 子类实现具体的模糊测试策略
}

// 基类提供的辅助方法
final func execute(_ program: Program, withTimeout timeout: UInt32? = nil) -> ExecutionOutcome {
    // 1. 应用后处理器
    let program = postProcessor?.process(program, for: fuzzer) ?? program
    
    // 2. 发送 ProgramGenerated 事件
    fuzzer.dispatchEvent(fuzzer.events.ProgramGenerated, data: program)
    
    // 3. 执行程序
    let execution = fuzzer.execute(program, withTimeout: timeout, purpose: .fuzzing)
    
    // 4. 根据执行结果分发事件
    switch execution.outcome {
        case .crashed(let termsig):
            // 处理崩溃
            fuzzer.processCrash(...)
            
        case .differential:
            // 处理差异
            fuzzer.processDifferential(...)
            
        case .succeeded:
            // 处理成功执行
            if let aspects = fuzzer.evaluator.evaluate(execution) {
                fuzzer.processMaybeInteresting(program, havingAspects: aspects, origin: .local)
            }
            
        case .failed(_):
            // 处理失败
            fuzzer.dispatchEvent(fuzzer.events.InvalidProgramFound, data: program)
            
        case .timedOut:
            // 处理超时
            fuzzer.dispatchEvent(fuzzer.events.TimeOutFound, data: program)
    }
    
    return execution.outcome
}
```

#### 扩展示例：自定义引擎

```swift
import Foundation
import Fuzzilli

/// 自定义的模糊测试引擎示例
public class MyCustomEngine: FuzzEngine {
    private let numMutations: Int
    
    public init(numMutations: Int = 3) {
        self.numMutations = numMutations
        super.init(name: "MyCustomEngine")
    }
    
    override public func fuzzOne(_ group: DispatchGroup) {
        // 1. 从语料库选择样本
        var parent = fuzzer.corpus.randomElementForMutating()
        
        // 2. 应用自定义预处理
        parent = preprocess(parent)
        
        // 3. 执行多轮变异
        for _ in 0..<numMutations {
            guard let mutated = mutate(parent) else { continue }
            
            // 4. 执行并处理结果
            let outcome = execute(mutated)
            
            // 5. 如果成功，继续变异该程序
            if outcome == .succeeded {
                parent = mutated
            }
        }
    }
    
    private func preprocess(_ program: Program) -> Program {
        // 自定义预处理逻辑
        let b = fuzzer.makeBuilder()
        b.buildPrefix()
        b.append(program)
        return b.finalize()
    }
    
    private func mutate(_ program: Program) -> Program? {
        // 使用变异器进行变异
        let mutator = fuzzer.mutators.randomElement()
        return mutator.mutate(program, for: fuzzer)
    }
}
```

#### 在 CLI 中注册自定义引擎

编辑 `Sources/FuzzilliCli/main.swift`:

```swift
let engineName = args["--engine"] ?? "mutation"

switch engineName {
case "mycustom":
    engine = MyCustomEngine(numMutations: consecutiveMutations)
case "hybrid":
    // ... 现有代码
default:
    engine = MutationEngine(numConsecutiveMutations: consecutiveMutations)
}
```

---

### 2.2 Mutator (变异器) ⭐⭐⭐

**重要性**: ★★★★★ (核心扩展点)

**文件位置**: `Sources/Fuzzilli/Mutators/Mutator.swift`

#### 核心功能

变异器负责修改现有程序以产生新程序。

#### 类层次结构

```swift
public class Mutator: Contributor {
    // 模板方法模式
    public final func mutate(_ program: Program, for fuzzer: Fuzzer) -> Program? {
        let b = fuzzer.makeBuilder(forMutating: program)
        b.traceHeader("Mutating \(program.id) with \(name)")
        return mutate(program, using: b, for: fuzzer)
    }
    
    // 子类实现此方法
    func mutate(_ program: Program, using b: ProgramBuilder, for fuzzer: Fuzzer) -> Program?
}

// 现有变异器
public class InputMutator: Mutator           // 输入变异
public class OperationMutator: Mutator       // 操作变异
public class SpliceMutator: Mutator          // 拼接变异
public class CodeGenMutator: Mutator         // 代码生成变异
public class ExplorationMutator: Mutator     // 探索变异
public class ProbingMutator: Mutator         // 探测变异
public class FixupMutator: Mutator           // 修复变异
```

#### 扩展示例：自定义变异器

```swift
import Foundation
import Fuzzilli

/// 自定义变异器：交换两个随机指令的位置
public class SwapInstructionsMutator: Mutator {
    override init(name: String? = nil) {
        super.init(name: name ?? "SwapInstructionsMutator")
    }
    
    override func mutate(_ program: Program, using b: ProgramBuilder, for fuzzer: Fuzzer) -> Program? {
        // 1. 检查程序是否足够大
        guard program.size >= 2 else { return nil }
        
        // 2. 选择两个随机位置
        let pos1 = Int.random(in: 0..<program.size)
        var pos2 = Int.random(in: 0..<program.size)
        
        // 确保位置不同
        while pos2 == pos1 {
            pos2 = Int.random(in: 0..<program.size)
        }
        
        // 3. 复制程序并交换指令
        let instructions = Array(program.code)
        var newInstructions = instructions
        newInstructions[pos1] = instructions[pos2]
        newInstructions[pos2] = instructions[pos1]
        
        // 4. 尝试构建新程序（可能需要调整变量引用）
        do {
            for instr in newInstructions {
                // 需要处理变量重映射
                // 这里简化处理
                b.append(instr)
            }
            return b.finalize()
        } catch {
            return nil
        }
    }
}

/// 更智能的变异器：类型感知的输入替换
public class SmartInputMutator: Mutator {
    override func mutate(_ program: Program, using b: ProgramBuilder, for fuzzer: Fuzzer) -> Program? {
        // 1. 选择一个随机指令
        guard let instr = program.code.randomElement() else { return nil }
        
        // 2. 选择一个输入变量进行替换
        guard let inputToReplace = instr.inputs.randomElement() else { return nil }
        
        // 3. 查找类型兼容的替代变量
        let inputType = b.type(of: inputToReplace)
        let candidates = b.visibleVariables.filter { variable in
            let varType = b.type(of: variable)
            return varType.Is(inputType) || varType.Is(.jsAnything)
        }
        
        // 4. 如果没有候选，返回 nil
        guard let replacement = candidates.randomElement() else { return nil }
        
        // 5. 复制程序并替换输入
        for originalInstr in program.code {
            let newInputs = originalInstr.inputs.map { 
                $0 == inputToReplace ? replacement : b.adopt($0) 
            }
            b.append(Instruction(originalInstr.op, inouts: newInputs, flags: originalInstr.flags))
        }
        
        return b.finalize()
    }
}
```

#### 注册变异器

在 `main.swift` 中添加：

```swift
var mutators = WeightedList([
    (ExplorationMutator(), 3),
    (SmartInputMutator(), 2),  // 添加自定义变异器
    // ... 其他变异器
])
```

---

### 2.3 CodeGenerator (代码生成器) ⭐⭐⭐

**重要性**: ★★★★★ (核心扩展点)

**文件位置**: `Sources/Fuzzilli/CodeGen/CodeGenerator.swift`

#### 核心功能

代码生成器负责生成新的 FuzzIL 指令。

#### 定义方式

```swift
// 简单形式 - 无输入
CodeGenerator("IntegerGenerator") { b in
    b.loadInt(b.genInt())
}

// 单输入形式
CodeGenerator("UnaryOp", inputs: .preferred(.number)) { b, operand in
    b.unary(operand, with: chooseUniform(from: allUnaryOperators))
}

// 双输入形式
CodeGenerator("BinOp", inputs: .preferred(.number, .number)) { b, lhs, rhs in
    b.binary(lhs, rhs, with: chooseUniform(from: allBinaryOperators))
}

// 严格输入形式
CodeGenerator("FunctionCall", inputs: .required(.function())) { b, f in
    let args = b.randomArguments(forCalling: f)
    b.callFunction(f, withArgs: args)
}
```

#### 输入约束类型

```swift
public struct Inputs {
    // 宽松模式：偏好某种类型，但可以使用其他类型
    .preferred(type1, type2, ...)
    
    // 严格模式：只使用指定类型
    .required(type1, type2, ...)
    
    // 无输入
    .none
    
    // 常用预设
    .one          // 一个 .jsAnything 输入
    .two          // 两个 .jsAnything 输入
    .three        // 三个 .jsAnything 输入
}
```

#### 扩展示例：自定义代码生成器

```swift
import Foundation
import Fuzzilli

// 1. 生成特定 API 调用
let arrayMapGenerator = CodeGenerator("ArrayMapGenerator", inputs: .preferred(.array)) { b, arr in
    // 生成 arr.map(x => x * 2) 这样的代码
    let callback = b.buildPlainFunction(with: .parameters(n: 1)) { params in
        let doubled = b.binary(params[0], b.loadInt(2), with: .Mul)
        b.doReturn(doubled)
    }
    
    let result = b.callMethod("map", of: arr, withArgs: [callback])
    
    // 添加类型信息
    b.setType(of: result, to: .array)
}

// 2. 生成 Promise 相关代码
let promiseGenerator = CodeGenerator("PromiseChain", inputs: .preferred(.jsAnything)) { b, value in
    // 生成 Promise.resolve(value).then(x => x + 1)
    let promiseConstructor = b.loadBuiltin("Promise")
    let resolvedPromise = b.callMethod("resolve", of: promiseConstructor, withArgs: [value])
    
    let thenCallback = b.buildPlainFunction(with: .parameters(n: 1)) { params in
        let incremented = b.binary(params[0], b.loadInt(1), with: .Add)
        b.doReturn(incremented)
    }
    
    b.callMethod("then", of: resolvedPromise, withArgs: [thenCallback])
}

// 3. 生成 TypedArray 操作
let typedArrayGenerator = CodeGenerator("TypedArrayOps", inputs: .preferred(.integer)) { b, length in
    // 生成 new Uint8Array(length)
    let uint8Constructor = b.loadBuiltin("Uint8Array")
    let typedArray = b.construct(uint8Constructor, withArgs: [length])
    
    // 填充一些值
    b.buildRepeatLoop(n: 10) { i in
        let randomValue = b.loadInt(Int32.random(in: 0...255))
        b.setElement(i, of: typedArray, to: randomValue)
    }
    
    // 计算总和
    let sumVar = b.loadInt(0)
    b.buildRepeatLoop(n: 10) { i in
        let element = b.getElement(i, of: typedArray)
        let newSum = b.binary(sumVar, element, with: .Add)
        b.reassign(sumVar, to: newSum)
    }
}

// 4. WebAssembly 相关生成器（需要启用 wasm）
let wasmModuleGenerator = CodeGenerator("WasmModuleGen") { b in
    b.buildWasmModule { module in
        // 定义函数类型
        let signature = module.buildSignature(parameters: [.i32], results: [.i32])
        
        // 导出函数
        module.export(function: "add", withSignature: signature) { funcBuilder in
            let params = funcBuilder.parameters
            let result = funcBuilder.binary(params[0], params[1], with: .Add)
            funcBuilder.doReturn(result)
        }
    }
}
```

#### 权重配置

编辑 `Sources/Fuzzilli/CodeGen/CodeGeneratorWeights.swift`:

```swift
public let codeGeneratorWeights: [(String, Int)] = [
    ("IntegerGenerator", 10),
    ("StringGenerator", 8),
    ("ArrayMapGenerator", 5),      // 自定义生成器权重
    ("PromiseChain", 3),           // 自定义生成器权重
    // ...
]
```

---

### 2.4 ProgramBuilder (程序构建器) ⭐⭐⭐

**重要性**: ★★★★★ (最常用的 API)

**文件位置**: `Sources/Fuzzilli/Base/ProgramBuilder.swift`

#### 核心功能

ProgramBuilder 是构建 FuzzIL 程序的主要工具类，提供：
- 指令构建和追加
- 类型推断和管理
- 作用域管理
- 上下文跟踪

#### 主要 API

```swift
public class ProgramBuilder {
    // ========== 基础构建 ==========
    
    // 加载常量
    func loadInt(_ value: Int32) -> Variable
    func loadFloat(_ value: Double) -> Variable
    func loadString(_ value: String) -> Variable
    func loadBoolean(_ value: Bool) -> Variable
    func loadUndefined() -> Variable
    func loadNull() -> Variable
    
    // 加载内置对象
    func loadBuiltin(_ name: String) -> Variable
    
    // ========== 二元运算 ==========
    
    func binary(_ lhs: Variable, _ rhs: Variable, with op: BinaryOperator) -> Variable
    
    // 可用操作符
    enum BinaryOperator {
        case Add, Sub, Mul, Div, Mod
        case BitAnd, BitOr, BitXor, ShiftLeft, ShiftRight
        case And, Or
        case Equal, NotEqual, Less, LessEqual, Greater, GreaterEqual
    }
    
    // ========== 一元运算 ==========
    
    func unary(_ operand: Variable, with op: UnaryOperator) -> Variable
    
    enum UnaryOperator {
        case Neg, Not, BitNot
        case TypeOf
    }
    
    // ========== 对象操作 ==========
    
    // 创建对象
    func createObject(with properties: [String: Variable]) -> Variable
    
    // 属性访问
    func getProperty(_ name: String, of object: Variable) -> Variable
    func setProperty(_ name: String, of object: Variable, to value: Variable)
    
    // 索引访问
    func getElement(_ index: Variable, of object: Variable) -> Variable
    func setElement(_ index: Variable, of object: Variable, to value: Variable)
    
    // ========== 函数操作 ==========
    
    // 定义函数
    func buildPlainFunction(with params: FunctionParameters, body: (ProgramBuilder) -> ()) -> Variable
    
    // 调用函数
    func callFunction(_ function: Variable, withArgs args: [Variable]) -> Variable
    
    // 调用方法
    func callMethod(_ name: String, of object: Variable, withArgs args: [Variable]) -> Variable
    
    // ========== 控制流 ==========
    
    // If-Else
    func buildIfElse(condition: Variable, thenBody: (ProgramBuilder) -> (), elseBody: (ProgramBuilder) -> ()?)
    
    // For 循环
    func buildForLoop(start: Variable, condition: Variable, step: Variable, body: (ProgramBuilder) -> ())
    
    // While 循环
    func buildWhileLoop(condition: Variable, body: (ProgramBuilder) -> ())
    
    // Repeat 循环
    func buildRepeatLoop(n: Int, body: (ProgramBuilder, Variable) -> ())
    
    // Try-Catch
    func buildTryCatch(tryBody: (ProgramBuilder) -> (), catchBody: ((Variable) -> ())?)
    
    // ========== 高级功能 ==========
    
    // 类型查询
    func type(of variable: Variable) -> ILType
    
    // 随机变量选择
    func randomVariable() -> Variable
    func randomVariable(ofType type: ILType) -> Variable?
    func randomJsVariable() -> Variable
    
    // 参数生成
    func randomArguments(forCalling function: Variable) -> [Variable]
    
    // ========== 工具方法 ==========
    
    // 构建前缀（生成一些基础变量）
    func buildPrefix()
    
    // 生成随机代码
    func build(n: Int)
    
    // 完成构建
    func finalize() -> Program
}
```

#### 使用示例

```swift
// 示例 1: 构建一个简单的函数
func buildExampleFunction(b: ProgramBuilder) {
    let funcVar = b.buildPlainFunction(with: .parameters(n: 2)) { params in
        // params[0] 和 params[1] 是函数参数
        let sum = b.binary(params[0], params[1], with: .Add)
        b.doReturn(sum)
    }
    
    // 调用函数
    let arg1 = b.loadInt(10)
    let arg2 = b.loadInt(20)
    let result = b.callFunction(funcVar, withArgs: [arg1, arg2])
}

// 示例 2: 构建带异常处理的代码
func buildWithExceptionHandling(b: ProgramBuilder) {
    b.buildTryCatch(
        tryBody: { b in
            let riskyOp = b.loadBuiltin("JSON")
            let parsed = b.callMethod("parse", of: riskyOp, withArgs: [b.loadString("{}")])
            b.callMethod("log", of: b.loadBuiltin("console"), withArgs: [parsed])
        },
        catchBody: { exception in
            b.callMethod("error", of: b.loadBuiltin("console"), withArgs: [exception])
        }
    )
}

// 示例 3: 构建复杂对象
func buildComplexObject(b: ProgramBuilder) {
    // 创建嵌套对象
    let innerObj = b.createObject(with: [
        "x": b.loadInt(10),
        "y": b.loadInt(20)
    ])
    
    let outerObj = b.createObject(with: [
        "inner": innerObj,
        "name": b.loadString("test"),
        "data": b.createArray(with: [
            b.loadInt(1),
            b.loadInt(2),
            b.loadInt(3)
        ])
    ])
    
    // 访问嵌套属性
    let x = b.getProperty("x", of: b.getProperty("inner", of: outerObj))
}
```

---

### 2.5 Corpus (语料库) ⭐⭐

**重要性**: ★★★★☆

**文件位置**: `Sources/Fuzzilli/Corpus/Corpus.swift`

#### 核心协议

```swift
public protocol Corpus: ComponentBase {
    var size: Int { get }
    var isEmpty: Bool { get }
    var supportsFastStateSynchronization: Bool { get }
    
    // 添加程序
    func add(_ program: Program, _ aspects: ProgramAspects)
    
    // 用于拼接的随机元素
    func randomElementForSplicing() -> Program
    
    // 用于变异的随机元素
    func randomElementForMutating() -> Program
    
    // 获取所有程序
    func allPrograms() -> [Program]
    
    // 状态同步（用于分布式）
    func exportState() throws -> Data
    func importState(_ buffer: Data) throws
}
```

#### 扩展示例：自定义语料库

```swift
import Foundation
import Fuzzilli

/// 基于优先级的语料库
public class PriorityCorpus: ComponentBase, Corpus {
    private struct Entry {
        let program: Program
        var priority: Double
        var mutationCount: Int
    }
    
    private var entries: [Entry] = []
    private let maxSize: Int
    
    public init(maxSize: Int) {
        self.maxSize = maxSize
        super.init(name: "PriorityCorpus")
    }
    
    public var size: Int { entries.count }
    public var isEmpty: Bool { entries.isEmpty }
    public var supportsFastStateSynchronization: Bool { false }
    
    public func add(_ program: Program, _ aspects: ProgramAspects) {
        // 计算优先级（基于覆盖边数量等）
        let priority = Double(aspects.newEdges.count)
        
        entries.append(Entry(program: program, priority: priority, mutationCount: 0))
        
        // 如果超过最大大小，移除低优先级样本
        if entries.count > maxSize {
            entries.sort { $0.priority > $1.priority }
            entries.removeLast()
        }
    }
    
    public func randomElementForSplicing() -> Program {
        // 按优先级加权随机选择
        let totalPriority = entries.map { $0.priority }.reduce(0, +)
        var random = Double.random(in: 0...totalPriority)
        
        for entry in entries {
            random -= entry.priority
            if random <= 0 {
                return entry.program
            }
        }
        
        return entries.randomElement()!.program
    }
    
    public func randomElementForMutating() -> Program {
        // 均匀随机选择
        let idx = Int.random(in: 0..<entries.count)
        entries[idx].mutationCount += 1
        return entries[idx].program
    }
    
    public func allPrograms() -> [Program] {
        return entries.map { $0.program }
    }
    
    public func exportState() throws -> Data {
        throw NSError(domain: "PriorityCorpus", code: 1, userInfo: [NSLocalizedDescriptionKey: "Not implemented"])
    }
    
    public func importState(_ buffer: Data) throws {
        throw NSError(domain: "PriorityCorpus", code: 1, userInfo: [NSLocalizedDescriptionKey: "Not implemented"])
    }
}
```

---

### 2.6 Lifter (提升器) ⭐⭐

**重要性**: ★★★★☆

**文件位置**: `Sources/Fuzzilli/Lifting/Lifter.swift`

#### 核心协议

```swift
public protocol Lifter {
    func lift(_ program: Program, withOptions options: LiftingOptions) -> String
}

public struct LiftingOptions: OptionSet {
    public static let includeComments = LiftingOptions(rawValue: 1 << 0)
    public static let includeLineNumbers = LiftingOptions(rawValue: 1 << 1)
}
```

#### JavaScriptLifter 配置

```swift
let lifter = JavaScriptLifter(
    prefix: "'use strict';\n",           // 前置代码
    suffix: "\n// End of program",        // 后置代码
    ecmaVersion: .es2015,                 // ECMAScript 版本
    environment: environment,             // 环境模型
    alwaysEmitVariables: false            // 是否总是发射变量声明
)
```

#### 自定义提升器

```swift
import Foundation
import Fuzzilli

/// 自定义提升器：添加调试输出
public class DebugJavaScriptLifter: JavaScriptLifter {
    override public func lift(_ program: Program, withOptions options: LiftingOptions) -> String {
        var result = super.lift(program, withOptions: options)
        
        // 在开头添加调试信息
        let debugHeader = """
        console.log('=== Fuzzilli Program ===');
        console.log('Program ID: \(program.id)');
        console.log('Size: \(program.size) instructions');
        
        """
        
        return debugHeader + result
    }
}
```

---

### 2.7 Evaluator (评估器) ⭐⭐

**重要性**: ★★★★☆

**文件位置**: `Sources/Fuzzilli/Evaluation/ProgramCoverageEvaluator.swift`

#### 核心协议

```swift
public protocol ProgramEvaluator: ComponentBase {
    func evaluate(_ execution: Execution) -> ProgramAspects?
}
```

#### 覆盖率评估器

```swift
public class ProgramCoverageEvaluator: ComponentBase, ProgramEvaluator {
    private let runner: ScriptRunner
    
    public func evaluate(_ execution: Execution) -> ProgramAspects? {
        // 提取覆盖率位图
        let bitmap = extractCoverageBitmap(execution)
        
        // 计算新的覆盖边
        let newEdges = computeNewEdges(bitmap)
        
        if !newEdges.isEmpty {
            return ProgramAspects(newEdges: newEdges)
        }
        
        return nil
    }
    
    // 评估崩溃的唯一性
    public func evaluateCrash(_ execution: Execution) -> CrashInformation? {
        // 分析崩溃信息
        // 确定是否是唯一的崩溃
    }
}
```

#### 自定义评估器

```swift
import Foundation
import Fuzzilli

/// 自定义评估器：结合覆盖率和性能指标
public class PerformanceAwareEvaluator: ComponentBase, ProgramEvaluator {
    private let baseEvaluator: ProgramCoverageEvaluator
    
    public init(runner: ScriptRunner) {
        self.baseEvaluator = ProgramCoverageEvaluator(runner: runner)
        super.init(name: "PerformanceAwareEvaluator")
    }
    
    public func evaluate(_ execution: Execution) -> ProgramAspects? {
        guard let aspects = baseEvaluator.evaluate(execution) else {
            return nil
        }
        
        // 考虑执行时间
        let execTime = execution.execTime
        
        // 如果执行太快，可能不够"有趣"
        if execTime < 0.001 {  // 小于 1ms
            // 降低权重或丢弃
            return nil
        }
        
        // 添加性能相关的方面
        aspects.executionTime = execTime
        
        return aspects
    }
}
```

---

### 2.8 Minimizer (最小化器) ⭐⭐

**重要性**: ★★★★☆

**文件位置**: `Sources/Fuzzilli/Minimization/Minimizer.swift`

#### 核心功能

```swift
public class Minimizer: ComponentBase {
    // 获取最小化后的副本
    public func withMinimizedCopy(
        _ program: Program,
        withAspects aspects: ProgramAspects,
        limit: Double,
        completionHandler: @escaping (Program) -> ()
    ) {
        // 最小化逻辑
        // 1. 尝试移除每条指令
        // 2. 检查是否仍触发相同的行为
        // 3. 重复直到无法进一步最小化
    }
}
```

#### 最小化策略

1. **通用指令约简**: 逐个移除指令
2. **内联约简**: 内联函数调用
3. **Guard 移除**: 转换 guarded 操作为 unguarded
4. **参数简化**: 移除不必要的函数参数
5. **变量合并**: 合并包含相同值的变量

---

### 2.9 Module (可选模块) ⭐

**重要性**: ★★★☆☆

**文件位置**: `Sources/Fuzzilli/Modules/`

#### 核心协议

```swift
public protocol Module: ComponentBase {
    // 模块可以有自己的初始化逻辑
}
```

#### 现有模块

1. **Statistics**: 收集统计信息
2. **NetworkSync**: 网络同步（分布式）
3. **ThreadSync**: 线程同步（多进程）
4. **Storage**: 存储到磁盘

#### 自定义模块示例

```swift
import Foundation
import Fuzzilli

/// 自定义模块：HTTP 通知
public class HttpNotificationModule: Module {
    private let webhookUrl: String
    
    public init(webhookUrl: String) {
        self.webhookUrl = webhookUrl
        super.init(name: "HttpNotification")
    }
    
    override func initialize() {
        // 发现崩溃时发送通知
        fuzzer.registerEventListener(for: fuzzer.events.CrashFound) { event in
            if event.isUnique {
                self.sendNotification(
                    title: "Unique Crash Found!",
                    message: "Program ID: \(event.program.id)"
                )
            }
        }
        
        // 发现有趣程序时发送通知
        fuzzer.registerEventListener(for: fuzzer.events.InterestingProgramFound) { event in
            self.sendNotification(
                title: "Interesting Program",
                message: "New coverage found"
            )
        }
    }
    
    private func sendNotification(title: String, message: String) {
        // HTTP POST 到 webhook
        let payload: [String: String] = [
            "title": title,
            "message": message,
            "timestamp": "\(Date().timeIntervalSince1970)"
        ]
        
        // 发送 HTTP 请求...
    }
}
```

---

### 2.10 Profile (配置文件) ⭐⭐

**重要性**: ★★★★☆

**文件位置**: `Sources/FuzzilliCli/Profiles/`

#### Profile 结构

```swift
public struct Profile {
    // JS 引擎参数
    let processArgs: (Bool) -> [String]
    let processEnv: [String: String]
    
    // 执行配置
    let maxExecsBeforeRespawn: Int
    let timeout: Timeout
    
    // 语言支持
    let ecmaVersion: ECMAVersion
    
    // 启动测试
    let startupTests: [(String, ExpectedStartupTestResult)]
    
    // 环境扩展
    let additionalBuiltins: [String: ILType]
    let additionalObjectGroups: [ObjectGroup]
    let additionalEnumerations: [Enumeration]
    
    // 禁用的组件
    let disabledCodeGenerators: Set<String>
    let disabledMutators: Set<String>
    
    // 可选的后处理器
    let optionalPostProcessor: FuzzingPostProcessor?
    
    // 是否是差异模糊测试
    let isDifferential: Bool
}
```

#### 自定义 Profile 示例

```swift
import Foundation
import Fuzzilli

let myCustomProfile = Profile(
    processArgs: { randomize in
        var args = ["--noopt", "--nodebug"]
        if randomize {
            args.append("--random-seed=\(Int.random(in: 0...10000))")
        }
        return args
    },
    processEnv: [:],
    maxExecsBeforeRespawn: 10000,
    timeout: .value(200),
    ecmaVersion: .es2020,
    startupTests: [
        ("print('hello')", .shouldSucceed),
        ("throw 'test'", .shouldCrash),
    ],
    additionalBuiltins: [
        "myCustomBuiltin": .function([.string] => .integer)
    ],
    additionalObjectGroups: [],
    additionalEnumerations: [],
    disabledCodeGenerators: [],
    disabledMutators: [],
    optionalPostProcessor: nil,
    isDifferential: false
)

// 注册 Profile
profiles["mycustom"] = myCustomProfile
```

---

## 二次开发优先级

### 高优先级（推荐首先扩展）

1. **CodeGenerator** ⭐⭐⭐⭐⭐
   - 最容易添加
   - 立即见效
   - 风险低
   
2. **Mutator** ⭐⭐⭐⭐⭐
   - 中等难度
   - 显著提升模糊测试能力
   - 可组合使用

3. **Profile** ⭐⭐⭐⭐
   - 针对不同 JS 引擎
   - 配置特定功能
   - 支持新的 API

### 中优先级（深入定制）

4. **Module** ⭐⭐⭐
   - 添加额外功能
   - 如通知、监控等
   - 模块化设计

5. **Corpus** ⭐⭐⭐
   - 改进语料管理
   - 影响长期效果
   - 需要实验验证

### 低优先级（核心改进）

6. **FuzzEngine** ⭐⭐
   - 核心策略变更
   - 需要深入理解
   - 影响全局

7. **Evaluator** ⭐⭐
   - 评估标准变更
   - 需要覆盖率支持
   - 难以调试

---

## 常见扩展场景

### 场景 1: 支持新的 JavaScript API

**步骤**:
1. 在 `Environment` 中添加类型信息
2. 创建对应的 `CodeGenerator`
3. 添加到权重配置
4. （可选）创建专门的 `ProgramTemplate`

**示例**: 支持 `Array.prototype.flatMap`

```swift
// 1. 添加类型信息（在 Profile 中）
additionalBuiltins: [
    "flatMap": .function([.function()] => .array)
]

// 2. 创建生成器
let flatMapGenerator = CodeGenerator("FlatMapGenerator", inputs: .preferred(.array)) { b, arr in
    let callback = b.buildPlainFunction(with: .parameters(n: 1)) { params in
        b.doReturn(params[0])  // 或其他变换
    }
    b.callMethod("flatMap", of: arr, withArgs: [callback])
}

// 3. 配置权重
codeGeneratorWeights.append(("FlatMapGenerator", 5))
```

### 场景 2: 针对特定漏洞类型的模糊测试

**步骤**:
1. 分析漏洞特征
2. 创建专门的 `CodeGenerator` 生成相关代码模式
3. 创建 `Mutator` 增强相关变异
4. （可选）创建 `ProgramTemplate`

**示例**: 类型混淆漏洞

```swift
// 1. 生成可能触发类型混淆的代码
let typeConfusionGenerator = CodeGenerator("TypeConfusion") { b in
    // 创建对象并修改原型
    let obj = b.createObject(with: ["value": b.loadInt(42)])
    let proto = b.createObject(with: ["toString": /* 自定义 toString */])
    b.setPrototypeOf(obj, to: proto)
    
    // 触发类型转换
    b.callMethod("toString", of: obj, withArgs: [])
}

// 2. 创建变异器
class PrototypeMutator: Mutator {
    override func mutate(_ program: Program, using b: ProgramBuilder, for fuzzer: Fuzzer) -> Program? {
        // 插入 setPrototypeOf 调用
        // ...
    }
}
```

### 场景 3: 分布式模糊测试优化

**步骤**:
1. 实现自定义 `Corpus` 管理策略
2. 优化 `NetworkSync` 模块
3. 调整 dropout 策略

### 场景 4: 性能优化

**优化点**:
1. 减少最小化开销
2. 优化语料库选择算法
3. 并行化执行
4. 缓存提升结果

---

## 开发最佳实践

### 1. 遵循现有模式

- 使用 `ComponentBase` 作为基类
- 遵循命名约定
- 使用现有的日志系统

### 2. 充分测试

```swift
// 单元测试示例
func testMyGenerator() {
    let fuzzer = makeTestFuzzer()
    let builder = fuzzer.makeBuilder()
    
    // 运行生成器
    let generator = MyCustomGenerator()
    generator.run(in: builder, with: [])
    
    let program = builder.finalize()
    
    // 验证
    XCTAssertGreaterThan(program.size, 0)
    XCTAssertTrue(program.isValid())
}
```

### 3. 使用 --inspect 模式

```bash
# 启用检查模式查看详细生成过程
swift run -c release FuzzilliCli \
    --profile=myprofile \
    --inspect \
    --storagePath=/tmp/test \
    /path/to/jsshell
```

### 4. 渐进式开发

1. 先实现基本功能
2. 在小规模测试
3. 调整参数和权重
4. 大规模部署

### 5. 文档化

- 为每个组件写注释
- 记录设计决策
- 提供使用示例

---

## 调试技巧

### 1. 使用详细日志

```bash
--logLevel=verbose
```

### 2. 查看生成的历史

```bash
# 启用检查模式后，查看 .fuzzil.history 文件
cat crashes/crash_xxx.fuzzil.history
```

### 3. 单步调试

```swift
// 在关键位置添加日志
logger.verbose("Generating arguments for signature: \(signature)")
```

### 4. 统计信息分析

```bash
# 启用统计导出
--exportStatistics
--statisticsExportInterval=1

# 分析统计信息
cat /tmp/fuzzilli/stats/statistics.json | jq
```

### 5. 性能分析

```bash
# 使用 Instruments (macOS)
instruments -t TimeProfiler \
    swift run -c release FuzzilliCli ...

# 或使用 perf (Linux)
perf record -g swift run -c release FuzzilliCli ...
perf report
```

---

## 总结

### 快速开始路径

1. **第一天**: 阅读文档，理解架构
2. **第二天**: 添加 1-2 个简单的 CodeGenerator
3. **第三天**: 创建一个自定义 Mutator
4. **第一周**: 实现完整的自定义 Profile
5. **第二周**: 尝试修改 Corpus 或 Engine

### 关键要点

- ✅ **从简单开始**: CodeGenerator 是最好的起点
- ✅ **充分利用现有设施**: ProgramBuilder、JSTyper 等
- ✅ **测试驱动**: 小步快跑，持续验证
- ✅ **社区贡献**: 参考现有代码，学习最佳实践

### 资源

- **源代码**: `Sources/Fuzzilli/` 目录
- **示例**: `Tests/FuzzilliTests/` 中的测试用例
- **文档**: `Docs/HowFuzzilliWorks.md`
- **Profile 示例**: `Sources/FuzzilliCli/Profiles/`

---

**文档版本**: 1.0  
**最后更新**: 2026-03-05  
**目标读者**: 二次开发者  
**前置知识**: Swift 编程、模糊测试基础
