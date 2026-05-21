
import sys
import os
from api_client import QAClient
from logger_setup import get_logger
import logging

# 设置日志级别为DEBUG以便查看详细输出
logger = get_logger("api_sim")
logging.getLogger("api_client").setLevel(logging.DEBUG)

def simulate_api_call():
    client = QAClient()
    test_question = "关于计算机组成原理，下列说法正确的是： A. CPU由运算器和控制器组成 B. 内存是外存的一种 C. 硬盘属于输入设备 D. 鼠标是输出设备"
    
    print(f"\n--- 开始模拟API调用 ---")
    print(f"测试题目: {test_question}")
    
    try:
        answer = client.answer(test_question)
        print(f"\n--- 调用成功 ---")
        print(f"最终提取答案: {answer}")
    except Exception as e:
        print(f"\n--- 调用失败 ---")
        print(f"错误信息: {str(e)}")

if __name__ == "__main__":
    simulate_api_call()
