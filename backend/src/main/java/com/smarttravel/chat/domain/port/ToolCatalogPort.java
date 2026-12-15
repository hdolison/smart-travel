package com.smarttravel.chat.domain.port;

import com.smarttravel.chat.domain.AgentTool;
import com.smarttravel.chat.domain.ToolRuntime;

import java.util.List;
import java.util.Set;

public interface ToolCatalogPort {

    Set<String> availableToolNames();

    List<AgentTool> bind(Set<String> toolNames, ToolRuntime runtime);
}
