package com.rollingstone.academy;

import com.fasterxml.jackson.databind.ObjectMapper;

import org.springframework.core.io.ClassPathResource;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.io.IOException;
import java.util.*;

@Controller
public class AcademyController {
    public record Link(String id, String title) {}

    public record Group(String id, String title, String icon, List<Link> lessons) {}

    public record Section(String id, String title, String body) {}

    public record Source(String name, String path, String origin, String text) {}

    public record Lesson(
            String id,
            String title,
            String summary,
            String status,
            String group,
            String icon,
            List<Section> sections,
            String code,
            List<String> sources,
            List<List<String>> diagram,
            String question) {}

    public record Catalog(List<Group> groups, List<Lesson> lessons, Map<String, Source> sources) {}

    private final Catalog catalog;
    private final Map<String, Lesson> index;

    public AcademyController(ObjectMapper mapper) throws IOException {
        try (var input = new ClassPathResource("lessons/catalog.json").getInputStream()) {
            catalog = mapper.readValue(input, Catalog.class);
        }
        var map = new LinkedHashMap<String, Lesson>();
        for (var lesson : catalog.lessons()) {
            if (map.put(lesson.id(), lesson) != null)
                throw new IllegalStateException("Duplicate lesson");
        }
        index = Collections.unmodifiableMap(map);
    }

    @ModelAttribute("groups")
    public List<Group> groups() {
        // Add the standalone HTML lesson to the MCP dropdown without changing the catalog.
        return catalog.groups().stream().map(group -> {
            if (!"mcp".equals(group.id())) return group;
            var links = new ArrayList<>(group.lessons());
            if (links.stream().noneMatch(link -> "mcp/langgraph-build-invoke".equals(link.id()))) {
                int position = 0;
                while (position < links.size()
                        && !"mcp/langgraph-mental-model".equals(links.get(position).id())) {
                    position++;
                }
                links.add(position, new Link("mcp/langgraph-build-invoke",
                        "LangGraph: Build and Execute"));
            }
            if (links.stream().noneMatch(link -> "mcp/langgraph-with-without-mcp".equals(link.id()))) {
                int position = 0;
                while (position < links.size()
                        && !"mcp/langgraph-mental-model".equals(links.get(position).id())) {
                    position++;
                }
                links.add(position, new Link("mcp/langgraph-with-without-mcp",
                        "LangGraph Without MCP vs. With MCP"));
            }
            return new Group(group.id(), group.title(), group.icon(), List.copyOf(links));
        }).toList();
    }

    @GetMapping("/")
    public String home(Model model) {
        model.addAttribute("lessons", catalog.lessons());
        model.addAttribute("currentPath", "");
        model.addAttribute("title", "Home");
        return "home";
    }

    @GetMapping("/learn/{group}/{topic}")
    public String lesson(@PathVariable String group, @PathVariable String topic, Model model) {
        var lesson = index.get(group + "/" + topic);
        if (lesson == null) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        int i = catalog.lessons().indexOf(lesson);
        model.addAttribute("lesson", lesson);
        model.addAttribute("title", lesson.title());
        model.addAttribute("currentPath", lesson.id());
        model.addAttribute(
                "sourceFiles", lesson.sources().stream().map(catalog.sources()::get).toList());
        model.addAttribute("previous", i > 0 ? catalog.lessons().get(i - 1) : null);
        model.addAttribute(
                "next", i + 1 < catalog.lessons().size() ? catalog.lessons().get(i + 1) : null);
        return "lesson";
    }
    @GetMapping("/learn/mcp/langgraph-build-invoke")
    public String langGraphBuildInvoke(Model model) {
        model.addAttribute("title", "LangGraph: Build Once, Execute on Invocation");
        model.addAttribute("currentPath", "mcp/langgraph-build-invoke");
        return "langgraph-build-invoke";
    }

    @GetMapping("/learn/mcp/langgraph-with-without-mcp")
    public String langGraphWithWithoutMcp(Model model) {
        model.addAttribute("title", "LangGraph Without MCP vs. With MCP");
        model.addAttribute("currentPath", "mcp/langgraph-with-without-mcp");
        return "langgraph-with-without-mcp";
    }

 @GetMapping("/runbook")
 public String runbook(Model model) {
  model.addAttribute("title", "Deployment Runbook");
  model.addAttribute("currentPath", "runbook");
  return "runbook";
 }
}
