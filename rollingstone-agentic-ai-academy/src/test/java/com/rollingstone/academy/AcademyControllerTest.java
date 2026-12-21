package com.rollingstone.academy;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.ObjectMapper;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.core.io.ClassPathResource;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest
@AutoConfigureMockMvc
class AcademyControllerTest {
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper mapper;

    @Test
    void homeAndAllLessonRoutes() throws Exception {
        mvc.perform(get("/")).andExpect(status().isOk()).andExpect(view().name("home"));
        try (var in = new ClassPathResource("lessons/catalog.json").getInputStream()) {
            var catalog = mapper.readValue(in, AcademyController.Catalog.class);
            for (var lesson : catalog.lessons())
                mvc.perform(get("/learn/" + lesson.id()))
                        .andExpect(status().isOk())
                        .andExpect(view().name("lesson"));
        }
    }

    @Test
    void unknownLessonReturns404() throws Exception {
        mvc.perform(get("/learn/unknown/unknown")).andExpect(status().isNotFound());
    }
}
