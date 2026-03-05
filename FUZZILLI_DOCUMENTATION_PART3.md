# Fuzzilli 项目完整技术文档 (第三部分)

## 覆盖率评估

### 覆盖率收集机制

#### 插桩方式

Fuzzilli 使用 LLVM 的 sanitizer coverage 进行插桩：

```bash
-fsanitize-coverage=trace-pc-guard
```

**要求**: Clang >= 4.0

#### 覆盖率存根

在目标 JS 引擎中添加小型代码存根：

```c
// 覆盖率收集存根
static uint32_t *start, *stop;

__attribute__((constructor))
void init_coverage() {
    // 初始化覆盖率位图
    start = __sanitizer_cov_trace_pc_guard_start;
    stop = __sanitizer_cov_trace_pc_guard_stop;
}

void __sanitizer_cov_trace_pc_guard(uint32_t *guard) {
    // 记录覆盖的边
    coverage_bitmap[*guard] = 1;
}
```

#### 位图处理

**边缘覆盖**:
- 每个基本块边界分配一个 guard 值
- 执行时设置对应的位
- 比较新旧位图发现新边缘

**新边缘计算**:
```swift
func computeNewEdges(_ currentBitmap: CoverageBitmap, 
                     _ knownBitmap: CoverageBitmap) -> Set<Edge> {
    var newEdges = Set<Edge>()
    
    for (edge, isHit) in currentBitmap {
        if isHit && !knownBitmap.contains(edge) {
            newEdges.insert(edge)
        }
    }
    
    return newEdges
}
```

### JIT 编译器覆盖率

#### 当前策略

Fuzzilli **只收集编译器代码的覆盖率**，不收集生成的 JIT 代码：

**原因**:
1. 实现简单
2. JIT 代码变化快（原始 JS 代码变异会导致生成的机器码快速变化）
3. 通常 JIT 编译器只编译执行多次的代码
4. 执行 JIT 编译代码的概率很高

#### 潜在改进

研究是否可以使用生成的 JIT 代码的覆盖率作为指导指标。

---

## 分布式模糊测试

### 架构设计

#### 树形层次结构

```
                    Root Instance
                         │
        ┌────────────────┼────────────────┐
        │                │                │
   Intermediate     Intermediate     Intermediate
        │                │                │
    ┌───┴───┐        ┌───┴───┐        ┌───┴───┐
    │       │        │       │        │       │
  Leaf    Leaf     Leaf    Leaf     Leaf    Leaf
```

**优势**:
- 避免单点过载
- 支持多核心和多机器扩展
- 灵活的拓扑结构

### 同步模式

#### 1. ThreadSync (线程同步)

**适用场景**: 同一进程内的多个实例

**实现**:
```swift
public class ThreadParent: Module {
    private let workers: [Fuzzer]
    
    public func addChild(_ child: Fuzzer) {
        workers.append(child)
        
        // 注册事件监听器
        child.registerEventListener(for: child.events.InterestingProgramFound) { program, origin in
            // 将有趣程序发送到父实例
            fuzzer.async {
                self.fuzzer.importProgram(program, origin: .remote(child.id))
            }
        }
    }
}
```

**特点**:
- 通过 DispatchQueue 同步
- 完全共享语料库
- 低开销

#### 2. NetworkSync (网络同步)

**适用场景**: 不同机器间的实例

**协议**: 基于 TCP 的简单协议

**消息类型**:
- `Connect`: 子节点连接到父节点
- `Disconnect`: 断开连接
- `NewProgram`: 发送新程序
- `CorpusSync`: 同步整个语料库

**实现**:
```swift
public class NetworkParent: Module {
    private var connections: [UUID: Connection] = [:]
    
    public func handleConnection(_ socket: Socket) {
        let connection = Connection(socket: socket)
        connection.startListening()
        
        connection.onReceive { message in
            switch message {
            case .newProgram(let program):
                fuzzer.importProgram(program, origin: .remote(connection.id))
            case .corpusRequest:
                sendCorpus(to: connection)
            }
        }
    }
}
```

### 语料库同步模式

#### 1. Full (完全同步)

**行为**: 
- 新发现的样本发送给父节点和子节点
- 所有实例有大致相同的语料库

**配置**: `--corpusSyncMode=full`（默认）

#### 2. Up (向上同步)

**行为**:
- 只发送给父节点
- 不发送给子节点
- 强制子节点生成自己的语料库

**优势**: 
- 可能导致更多样化的样本
- 父节点有完整语料库

**配置**: `--corpusSyncMode=up`

#### 3. Down (向下同步)

**行为**:
- 只发送给子节点
- 不发送给父节点

**适用场景**: 父节点导入语料库时

**配置**: `--corpusSyncMode=down`

#### 4. None (不同步)

**行为**: 不与任何实例同步

**适用场景**: 独立运行的实例

**配置**: `--corpusSyncMode=none`

### Dropout 机制

#### 目的

使多个实例"不那么相似"：
- 强制它们以不同方式（重新）发现边缘
- 增加整体多样性

#### 实现

```swift
public func importProgram(_ program: Program, 
                          origin: ProgramOrigin, 
                          enableDropout: Bool = false) -> ImportResult {
    if enableDropout && probability(config.dropoutRate) {
        return .dropped  // 丢弃该程序
    }
    
    // 正常导入逻辑
}
```

#### 配置

- `--dropoutRate=N`: 丢弃率（默认 0）
- `--markovDropoutRate=N`: 马尔可夫语料库的 dropout 率（默认 0.10）

---

## 构建与运行

### 构建步骤

#### 1. 下载 JavaScript 引擎源码

```bash
cd Targets/V8
# 查看支持的引擎
ls ../
```

#### 2. 应用补丁

```bash
cd Targets/V8
# 应用对应的补丁
patch -p1 < v8.patch
```

#### 3. 编译带覆盖率插桩的引擎

```bash
cd Targets/V8
./fuzzbuild.sh
```

**输出**: 带覆盖率插桩的 JS shell

#### 4. 编译 Fuzzilli

```bash
# Debug 模式
swift build

# Release 模式（推荐）
swift build -c release
```

#### 5. 运行模糊测试器

```bash
# 基本用法
swift run [-c release] FuzzilliCli --profile=<profile> /path/to/jsshell

# 示例：对 V8 进行模糊测试
swift run -c release FuzzilliCli --profile=v8 /path/to/v8/out/d8
```

### Docker 支持

#### 构建镜像

```bash
cd Cloud/Docker
./build.sh
```

#### 运行容器

```bash
docker run fuzzilli \
    swift run -c release FuzzilliCli --profile=v8 /path/to/d8
```

### Google Compute Engine

#### 配置

编辑 `Cloud/GCE/config-template.sh`:
```bash
PROJECT_ID="your-project"
INSTANCE_NAME="fuzzilli-worker"
MACHINE_TYPE="n1-standard-4"
```

#### 部署

```bash
cd Cloud/GCE
./push.sh      # 推送代码
./start.sh     # 启动实例
./stop.sh      # 停止实例
```

---

## 配置选项

### 命令行参数详解

#### 基本配置

```
--profile=name               选择预配置的引擎配置文件
                             可用配置：v8, jsc, spidermonkey, qjs, etc.

--jobs=n                     总模糊测试作业数
                             启动 1 个主实例 + (n-1) 个工作实例

--engine=name                模糊测试引擎
                             可用引擎：mutation (默认), hybrid, multi

--corpus=name                语料库调度器
                             可用调度器：basic (默认), markov
```

#### 日志与调试

```
--logLevel=level             日志级别
                             有效值：verbose, info, warning, error, fatal
                             默认：info

--diagnostics                启用诊断模式
                             保存失败或超时的程序
                             跟踪 REPRL 实例上的执行

--inspect                    启用检查模式
                             为每个有趣/崩溃的程序生成 .fuzzil.history 文件
                             详细描述程序是如何生成的
```

#### 超时控制

```
--timeout=n                  超时时间（毫秒）
                             默认：根据配置文件

--timeout=min,max            超时区间
                             实际超时由启动测试确定
                             示例：--timeout=200,400
```

#### 语料库管理

```
--minMutationsPerSample=n    样本至少被变异 N 次后才可能被丢弃
                             默认：25

--minCorpusSize=n            保持语料库最小样本数
                             默认：1000

--maxCorpusSize=n            语料库最大样本数
                             默认：无限制

--markovDropoutRate=p        马尔可夫语料库的 dropout 率
                             默认：0.10

--staticCorpus               静态语料库模式
                             不对语料库添加新样本
                             用于寻找 bug 的变体或重现 flaky 崩溃
```

#### 最小化控制

```
--minimizationLimit=p        最小化时保留原始指令的百分比
                             范围：0.0 - 1.0
                             默认：0.0（完全最小化）
                             
                             作用：避免"过度最小化"
                             保留可能有利于未来变异的代码
```

#### 存储与恢复

```
--storagePath=path           存储输出文件的目录
                             包含：crashes/, corpus/, statistics.json

--resume                     如果存储路径存在，导入语料库继续

--overwrite                  如果存储路径存在，删除所有数据重新开始

--tag=tag                    可选标签，关联到实例
                             存储在 settings.json 和崩溃样本中
                             用于标记目标版本等信息
```

#### 语料库导入

```
--importCorpus=path          导入现有 FuzzIL 程序语料库
                             路径必须指向目录
                             导入所有 .fzil 文件

--corpusImportMode=mode      语料库导入模式
                             可用模式：
                               default   - 只保留有趣的样本并最小化（默认）
                               full      - 保留所有成功执行的样本，不最小化
                               unminimized - 保留有趣的样本，不最小化
```

#### 分布式模糊测试

```
--instanceType=type          分布式模糊测试的实例类型
                             可用类型：
                               standalone  - 独立运行（默认）
                               root        - 接受其他实例连接
                               leaf        - 连接到父实例
                               intermediate - 既连接父实例也接受子实例

--bindTo=host:port           作为 root 或 intermediate 节点时绑定地址
                             默认：127.0.0.1:1337

--connectTo=host:port        作为 leaf 或 intermediate 节点时连接地址
                             默认：127.0.0.1:1337

--corpusSyncMode=mode        语料库同步模式
                             可用模式：full (默认), up, down, none
```

#### 高级选项

```
--consecutiveMutations=n     对每个样本执行连续变异次数
                             默认：5

--exportStatistics           导出统计信息
                             需要 --storagePath

--statisticsExportInterval=n 统计导出间隔（分钟）
                             默认：10
                             需要 --exportStatistics

--swarmTesting               启用 Swarm Testing 模式
                             为代码生成器随机选择权重

--argumentRandomization      启用 JS 引擎参数随机化

--additionalArguments=args   传递额外参数给 JS 引擎
                             多个参数用逗号分隔
                             示例：--additionalArguments="--noopt,--trace-turbo"

--wasm                       启用 Wasm 代码生成器

--forDifferentialFuzzing     启用外部差异模糊测试的特性
                             让 Lifter 生成更多局部变量
```

#### 运行限制

```
--maxIterations=n            运行指定迭代次数
                             默认：无限制

--maxRuntimeInHours=n        运行指定小时数
                             默认：无限制
```

### 配置文件 (Profiles)

#### V8Profile 示例

```swift
let v8Profile = Profile(
    processArgs: { randomize in
        var args = ["--noopt", "--nodebug"]
        if randomize {
            args.append("--random-seed=\(random())")
        }
        return args
    },
    ecmaVersion: .es2020,
    timeout: .value(250),
    startupTests: [
        ("print('test')", .shouldSucceed),
        ("throw 'test'", .shouldCrash),
    ],
    additionalBuiltins: [
        "%OptimizeFunctionOnNextCall": .function([.anything] => .undefined)
    ],
    disabledMutators: []
)
```

#### 配置项说明

- **processArgs**: JS 引擎启动参数
- **processEnv**: 环境变量
- **ecmaVersion**: 支持的 ECMAScript 版本
- **timeout**: 默认超时
- **startupTests**: 启动时执行的测试
- **additionalBuiltins**: 额外的内置函数
- **additionalObjectGroups**: 额外的对象组
- **disabledCodeGenerators**: 禁用的代码生成器
- **disabledMutators**: 禁用的变异器

---

## 实战应用

### 1. 基础模糊测试

#### 对 V8 进行模糊测试

```bash
# 编译 V8
cd Targets/V8
git checkout <revision>
patch -p1 < v8.patch
./fuzzbuild.sh

# 运行 Fuzzilli
cd ../../
swift build -c release
swift run -c release FuzzilliCli \
    --profile=v8 \
    --storagePath=/tmp/fuzzilli_v8 \
    --jobs=4 \
    Targets/V8/out/d8
```

#### 对 JavaScriptCore 进行模糊测试

```bash
# 编译 JSC
cd Targets/JavaScriptCore
git checkout <revision>
./fuzzbuild.sh

# 运行 Fuzzilli
cd ../../
swift run -c release FuzzilliCli \
    --profile=jsc \
    --storagePath=/tmp/fuzzilli_jsc \
    --jobs=8 \
    Targets/JavaScriptCore/jsc
```

### 2. 语料库恢复

#### 从之前的会话恢复

```bash
swift run -c release FuzzilliCli \
    --profile=v8 \
    --storagePath=/tmp/fuzzilli_v8 \
    --resume \
    Targets/V8/out/d8
```

#### 导入现有语料库

```bash
swift run -c release FuzzilliCli \
    --profile=v8 \
    --storagePath=/tmp/fuzzilli_new \
    --importCorpus=/path/to/existing/corpus \
    --corpusImportMode=default \
    Targets/V8/out/d8
```

### 3. Bug 变体搜索

使用静态语料库模式查找已知 bug 的变体：

```bash
swift run -c release FuzzilliCli \
    --profile=v8 \
    --storagePath=/tmp/fuzzilli_variant \
    --importCorpus=/path/to/crash/reproducer \
    --staticCorpus \
    --consecutiveMutations=10 \
    Targets/V8/out/d8
```

### 4. 分布式模糊测试

#### 配置父节点

```bash
# 在主机器上
swift run -c release FuzzilliCli \
    --profile=v8 \
    --instanceType=root \
    --bindTo=0.0.0.0:1337 \
    --storagePath=/data/fuzzilli_root \
    Targets/V8/out/d8
```

#### 配置子节点

```bash
# 在工作机器上
swift run -c release FuzzilliCli \
    --profile=v8 \
    --instanceType=leaf \
    --connectTo=192.168.1.100:1337 \
    --storagePath=/data/fuzzilli_leaf \
    --corpusSyncMode=up \
    Targets/V8/out/d8
```

### 5. 差异模糊测试

某些配置文件支持差异模糊测试（如 Dumpling）：

```bash
swift run -c release FuzzilliCli \
    --profile=v8_dumpling \
    --storagePath=/tmp/fuzzilli_diff \
    --jobs=1 \
    Targets/V8/out/d8
```

### 6. Wasm 模糊测试

启用 WebAssembly 支持：

```bash
swift run -c release FuzzilliCli \
    --profile=v8 \
    --wasm \
    --storagePath=/tmp/fuzzilli_wasm \
    Targets/V8/out/d8
```

### 7. 性能优化

#### 提高执行速度

```bash
# 使用 RELEASE 模式编译
swift build -c release

# 减少日志输出
--logLevel=warning

# 禁用诊断
# (不添加 --diagnostics 标志)

# 使用多线程
--jobs=16

# 调整超时
--timeout=100
```

#### 提高覆盖率

```bash
# 使用混合引擎
--engine=hybrid

# 增加连续变异次数
--consecutiveMutations=10

# 启用探索变异器
# (默认已启用)

# 使用马尔可夫语料库
--corpus=markov
```

### 8. 调试技巧

#### 检查生成的程序

```bash
# 启用检查模式
--inspect

# 查看 .fuzzil.history 文件
cat crashes/crash_001.fuzzil.history
```

#### 分析统计信息

```bash
# 启用统计导出
--exportStatistics
--statisticsExportInterval=5

# 查看 statistics.json
cat /tmp/fuzzilli/statistics.json | jq
```

#### 监控覆盖率增长

```bash
# 定期检查 corpus 大小
watch -n 5 'ls -la /tmp/fuzzilli/corpus/ | wc -l'

# 检查新崩溃
inotifywait -m /tmp/fuzzilli/crashes/
```

---

## 故障排除

### 常见问题

#### 1. 编译失败

**问题**: `swift build` 失败

**解决**:
```bash
# 清理构建缓存
rm -rf .build
swift package clean
swift build -c release

# 更新依赖
swift package update
```

#### 2. REPRL 失败

**问题**: "Too many consecutive REPRL failures"

**解决**:
- 检查 JS shell 是否正确编译
- 验证补丁是否正确应用
- 尝试增加 `--timeout`
- 检查是否有内存泄漏

#### 3. 语料库为空

**问题**: 长时间 fuzzing 后语料库仍然很小

**解决**:
- 检查覆盖率插桩是否正确
- 验证 evaluator 是否工作
- 尝试不同的代码生成器权重
- 增加 `--minCorpusSize`

#### 4. 崩溃不重现

**问题**: 发现的崩溃无法稳定重现

**解决**:
- 检查崩溃样本的 comments
- 查看 STDERR/STDOUT 输出
- 使用相同的 JS 引擎参数
- 可能需要多次运行

### 性能调优

#### CPU 使用率高

```bash
# 减少作业数
--jobs=4

# 降低日志级别
--logLevel=error
```

#### 内存使用率高

```bash
# 减小语料库大小
--maxCorpusSize=5000

# 减少并发 worker
--jobs=2

# 定期重启进程
# (调整 maxExecsBeforeRespawn)
```

#### 磁盘空间不足

```bash
# 禁用诊断
# (不添加 --diagnostics)

# 减少存储的崩溃数
# (需要在代码中修改)

# 定期清理旧语料
find /tmp/fuzzilli/corpus -mtime +7 -delete
```

---

## 总结

Fuzzilli 是一个功能强大的 JavaScript 引擎模糊测试工具，具有以下特点：

### 核心优势

1. **FuzzIL 中间语言**: 确保语法正确性，便于变异和分析
2. **类型系统**: 支持智能变异，平衡正确性和多样性
3. **多种引擎**: MutationEngine、HybridEngine、MultiEngine
4. **覆盖引导**: 自动导向高复杂度代码区域
5. **分布式支持**: 支持多线程和多机器扩展
6. **生态系统**: 完善的工具链和社区支持

### 适用场景

- **核心解释器漏洞**: JIT 编译器、优化器
- **类型混淆**: 类型推断错误
- **内存损坏**: UAF、OOB 读写
- **规范实现错误**: 边界条件、异常处理

### 最佳实践

1. **充分测试**: 运行 startup tests 验证配置
2. **持久化**: 使用 `--storagePath` 保存进度
3. **并行化**: 使用 `--jobs` 充分利用多核
4. **监控**: 定期检查统计信息和覆盖率
5. **分享**: 报告发现的漏洞，贡献代码和配置

### 未来方向

- **更好的指导指标**: 结合数据流分析
- **自动化模板**: 从 PoC 自动生成 ProgramTemplates
- **机器学习**: 学习有效的变异策略
- **多语言支持**: 扩展到其他动态语言

---

**文档版本**: 1.0  
**最后更新**: 2026-03-05  
**基于版本**: Fuzzilli main branch  

**参考资源**:
- 官方仓库：https://github.com/googleprojectzero/fuzzilli
- 详细文档：Docs/HowFuzzilliWorks.md
- 处理模型：Docs/ProcessingModel.md
- 云部署：Cloud/README.md
