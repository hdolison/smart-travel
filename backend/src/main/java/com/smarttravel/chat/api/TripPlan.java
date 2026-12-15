package com.smarttravel.chat.api;

import java.time.LocalDate;
import java.util.List;

public record TripPlan(String departureCity, String city, LocalDate startDate, LocalDate endDate,
                       Integer travelers, String budget, String pace, List<String> interests) {
}
