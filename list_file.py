import os
import csv
import sys

def get_all_files(directory):
    """递归获取目录下所有文件的相对路径"""
    file_list = []
    for root, dirs, files in os.walk(directory):
        for file in files:
            # 计算相对于起始目录的路径
            full_path = os.path.join(root, file)
            rel_path = os.path.relpath(full_path, directory)
            file_list.append(rel_path)
    return file_list

def write_to_csv(file_list, output_file):
    """将文件列表写入 CSV 文件（带表头）"""
    with open(output_file, 'w', newline='', encoding='utf-8') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['文件名'])          # 写入表头
        for file in file_list:
            writer.writerow([file])

def main():
    # 方式1：通过命令行参数指定目录（推荐）
    if len(sys.argv) >= 2:
        directory = sys.argv[1]
        if len(sys.argv) >= 3:
            output_file = sys.argv[2]
        else:
            # 默认输出文件名：目录名_files.csv
            dir_name = os.path.basename(os.path.normpath(directory))
            output_file = f"{dir_name}_files.csv"
    else:
        # 方式2：交互式输入目录
        directory = input("请输入要扫描的目录路径: ").strip()
        # 默认输出文件名
        dir_name = os.path.basename(os.path.normpath(directory))
        output_file = f"{dir_name}_files.csv"
        print(f"输出文件将保存为: {output_file}")

    # 检查目录是否存在
    if not os.path.isdir(directory):
        print(f"错误：目录 '{directory}' 不存在或不是一个有效的目录。")
        sys.exit(1)

    print(f"正在扫描目录: {directory}")
    files = get_all_files(directory)
    print(f"找到 {len(files)} 个文件。")

    write_to_csv(files, output_file)
    print(f"结果已保存至: {os.path.abspath(output_file)}")

if __name__ == "__main__":
    main()