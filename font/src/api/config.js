export const API_CONFIG = {
  // 用例拆解
  CASE_SPLIT: 'http://192.168.0.87:50200/test_agent_dev/v1/case_split',
  
  // 需求列表解析
  DEMAND_LIST: 'http://192.168.0.87:50100/test_agent_dev/v1/demand_list',
  
  // 执行结果判定
  EXECUTE_JUDGE: 'http://192.168.0.87:50200/test_agent_dev/v1/execute_judge',
  
  // 文件上传服务 
  FILE_UPLOAD: 'http://192.168.0.87:50500/test_agent_dev/v1/upload',
  
  // GUI Agent
  GUI_AGENT: 'http://192.168.0.87:50200/test_agent_dev/v1/gui_agent',
  
  // GUI Agent Key (Web)
  GUI_AGENT_WEB: 'http://192.168.0.80:13101/cv/gui_agent/gui_agent_web',
  
  // GUI Agent V2
  GUI_AGENT_V2: 'http://192.168.0.87:50200/test_agent_dev/v1/gui_agent_mai',
  
  // 功能引导搜索 (知识库问答)
  KB_CHAT: 'http://192.168.0.87:50400/test_agent_dev/v1/kb_chat',
  
  // 任务拆解
  TASK_SPLIT: 'http://192.168.0.87:50200/test_agent_dev/v1/task_split',
  
  // 测试用例生成·
  TEST_CASE: 'http://192.168.0.87:50100/test_agent_dev/v1/test_case',
  
  // 测试报文生成
  TEST_MESSAGE: 'http://192.168.0.87:50100/test_agent_dev/v1/test_message',
  
  // 测试点生成
  TEST_POINT: 'http://192.168.0.87:50100/test_agent_dev/v1/test_point',
  
  // 测试结果报告
  TEST_RESULT_REPORT: 'http://192.168.0.87:50300/test_agent_dev/v1/test_result_report',
};
